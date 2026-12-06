from streamlit.testing.v1 import AppTest


def test_app_loads_with_sample_data():
    at = AppTest.from_file("app.py", default_timeout=60).run()
    assert not at.exception
    assert len(at.metric) == 5


def test_agent_question_in_ui():
    at = AppTest.from_file("app.py", default_timeout=60).run()
    at.text_input[0].input("ytd utilisation").run()
    assert any("YTD Utilisation" in i.value for i in at.info)


def test_team_filter_in_ui():
    at = AppTest.from_file("app.py", default_timeout=60).run()
    at.multiselect[0].select("Team A").run()
    assert not at.exception
