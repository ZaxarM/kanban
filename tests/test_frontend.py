from html.parser import HTMLParser
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)
STATIC_DIR = Path(__file__).parents[1] / "app" / "static"


class FormNestingChecker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.form_depth = 0
        self.nested_form_found = False

    def handle_starttag(self, tag, attrs):
        if tag == "form":
            if self.form_depth:
                self.nested_form_found = True
            self.form_depth += 1

    def handle_endtag(self, tag):
        if tag == "form" and self.form_depth:
            self.form_depth -= 1


def test_card_delete_button_is_present_and_assets_are_versioned():
    response = client.get("/")

    assert response.status_code == 200
    assert 'id="delete-card-button"' in response.text
    assert '/static/app.js?v=3' in response.text
    assert '/static/styles.css?v=3' in response.text


def test_card_delete_button_is_initialized_before_usage():
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")

    assert "const deleteCardButton = $('#delete-card-button');" in app_js
    assert "typeof deleteCardButton" not in app_js
    assert "deleteCardButton.classList.toggle('hidden', !card);" in app_js


def test_dialogs_have_direct_close_handlers_and_backdrop_support():
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    assert "document.querySelectorAll('[data-close]')" in app_js
    assert "if (event.target === dialog) dialog.close();" in app_js
    assert 'data-close="board-dialog"' in html
    assert 'data-close="card-dialog"' in html
    assert 'aria-labelledby="board-dialog-title"' in html
    assert 'aria-labelledby="card-dialog-title"' in html


def test_frontend_does_not_nest_html_forms():
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    parser = FormNestingChecker()
    parser.feed(html)

    assert not parser.nested_form_found
    assert parser.form_depth == 0


def test_card_and_comment_forms_are_separate():
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    card_form_position = html.index('id="card-form"')
    card_form_end = html.index('</form>', card_form_position)
    comments_form_position = html.index('id="comment-form"')

    assert card_form_end < comments_form_position
