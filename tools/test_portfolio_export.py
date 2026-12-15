import portfolio_export as pe

SECRET = "AIza" + "x" * 35  # built at runtime so this file holds no key-shaped text


def project(tmp_path, files):
    root = tmp_path / "proj"
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf8")
    return root


def check(root, out=None):
    return pe.run(root, out, pe.DEFAULT_MARKERS)


def test_clean_project_is_exported_without_data_or_env_files(tmp_path):
    root = project(tmp_path, {"app.py": "print('hi')\n", "README.md": "# demo\n", ".env": "KEY=whatever\n",
                              "data/policy.pdf": "x", "notes.docx": "x", "secrets/key.txt": "x"})
    kept, skipped, findings, exported = check(root, tmp_path / "out")
    assert findings == [] and exported
    assert sorted(p.name for p in (tmp_path / "out").rglob("*") if p.is_file()) == ["README.md", "app.py"]
    assert skipped == {"env file": 1, "file type not allowed": 1}


def test_findings_block_the_export_and_report_location_not_text(tmp_path):
    root = project(tmp_path, {"a.py": f"KEY = '{SECRET}'\n", "b.py": "x = 1\n# mail me at ravi@acme.co.in\n"})
    kept, skipped, findings, exported = check(root, tmp_path / "out")
    assert not exported and not (tmp_path / "out").exists()
    assert ("BLOCK", "api-key", "a.py:1") in findings and ("BLOCK", "email", "b.py:2") in findings
    assert all(SECRET not in str(f) and "ravi" not in str(f) for f in findings)


def test_hardcoded_secret_flagged_but_placeholders_and_env_reads_are_not(tmp_path):
    root = project(tmp_path, {"a.py": "password = 'Sup3rSecretPw'\n",
                              "b.py": "password = 'changeme-please'\nkey = os.environ['API_KEY']\n"})
    kinds = {(f[1], f[2]) for f in check(root)[2]}
    assert ("hardcoded-secret", "a.py:1") in kinds and not any(w.startswith("b.py") for _, w in kinds)


def test_company_markers_and_local_paths_need_review(tmp_path):
    root = project(tmp_path, {"a.py": "# built for AcmeCorp\nPATH = 'D:\\\\projects\\\\data'\n"})
    found = {(s, k) for s, k, _ in pe.run(root, None, ["acmecorp"])[2]}
    assert ("REVIEW", "company-marker") in found and ("REVIEW", "local-path") in found


def test_git_project_scans_only_tracked_files(tmp_path):
    import subprocess

    root = project(tmp_path, {"a.py": "x = 1\n", "untracked.py": f"K='{SECRET}'\n"})
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "a.py"], cwd=root, check=True)
    assert check(root)[2] == []


def test_whatsapp_ids_and_international_numbers_are_blocked(tmp_path):
    root = project(tmp_path, {"a.py": "jid = '" + "9" + "1" + "9876543210" + "@s.whatsapp.net'\n",
                              "b.md": "call +44 7700900123 today\n", "c.py": "x = 1\n"})
    found = {(k, w.split(":")[0]) for s, k, w in check(root)[2] if s == "BLOCK"}
    assert ("whatsapp-id", "a.py") in found and ("intl-phone", "b.md") in found
    assert not any(w == "c.py" for _, w in found)
