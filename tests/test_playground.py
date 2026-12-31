from fastapi.testclient import TestClient

from app.main import app


def test_playground_serves_only_explicit_assets_outside_repo_cwd(consent_db, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with TestClient(app) as client:
        page = client.get("/playground")
        assert page.status_code == 200
        assert page.headers["content-type"].startswith("text/html")
        assert '<textarea id="request-json"' in page.text

        for asset, media_type in [("styles.css", "text/css"), ("playground.js", "text/javascript")]:
            path = f"/playground/{asset}"
            assert f'"{path}"' in page.text
            response = client.get(path)
            assert response.status_code == 200
            assert response.headers["content-type"].startswith(media_type)
            assert response.content

        assert client.get("/playground/index.html").status_code == 404
        preview = client.get("/playground/preview")
        assert preview.status_code == 405
        assert preview.headers["allow"] == "POST"
