from streamlit.testing.v1 import AppTest

def test_app_loads_with_sample_data():
    at = AppTest.from_file("app.py", default_timeout=30).run()
    assert not at.exception
    assert len(at.metric) == 4
    assert len(at.dataframe) == 1

def test_agent_question_in_ui():
    at = AppTest.from_file("app.py", default_timeout=30).run()
    at.text_input[0].input("ytd utilisation").run()
    assert "YTD Utilisation" in at.info[0].value

def test_team_filter_in_ui():
    at = AppTest.from_file("app.py", default_timeout=30).run()
    at.selectbox[1].select("Team A").run()
    assert not at.exception
