# ABOUTME: Exercises standing phone notices across rebuilds, delayed departures and replacement questions.
# ABOUTME: A submission in flight is distinct from a gateway acknowledgement.
import pytest

from phone_push import Notices

ENABLED = {"notify": True, "notify_done": True}

ASK = {"id": "1" * 32, "question": "Choose", "options": ["Red", "Blue"], "multi": False, "more": 0}


def row(question=ASK, session="pane", **fields):
    return {"session_id": session, "state": "blocked", "label": "Colours", "question": question, **fields}


def book():
    ids = iter([digit * 32 for digit in "abcdef"])
    return Notices(lambda: next(ids))


def test_a_question_open_at_start_waits_for_departure_and_one_gateway_receipt():
    notices = book()
    notices.update([row()], {})
    assert notices.due(0)
    assert notices.start(False, 0) == []
    first, = notices.start(True, 1)
    assert first.payload() == {"kind": "asks", "notice": "a" * 32, "session": "pane", "question": "1" * 32, "title": "Colours",
                               "text": "Choose", "buttons": [{"pick": 1, "label": "Red"}, {"pick": 2, "label": "Blue"}]}
    assert notices.start(True, 2) == []
    first.unreachable()
    assert notices.start(True, 3) == [first]
    first.received([], False, 4)
    notices.update([row()], {})
    assert notices.due(5) is False
    assert notices.start(True, 5) == []


def test_away_before_two_questions_in_one_wait_and_the_same_words_again():
    notices = book()
    notices.update([], {})
    assert notices.start(True, 0) == []
    for index, (question, digit) in enumerate([(ASK, "a"), (dict(ASK, id="2" * 32), "b")]):
        notices.update([row(question)], {})
        post, = notices.start(True, index)
        assert (post.id, post.payload()["question"]) == (digit * 32, question["id"])
        post.received(["phone"], False, index)
    notices.update([row(question, state="working")], {})
    assert notices.start(True, 3) == []
    assert notices.click(post.id, "phone", 1) is None
    notices.update([row(ASK)], {})
    again, = notices.start(True, 4)
    assert again.id == "c" * 32


def test_one_conversation_in_two_panes_and_a_wait_without_a_question():
    notices = book()
    panes = [row(), row(session="second")]
    conversations = {"pane": "shared", "second": "shared"}
    notices.update(panes, conversations)
    post, = notices.start(True, 1)
    post.received(["phone"], False, 1)
    notices.update(list(reversed(panes)), conversations)
    assert notices.start(True, 2) == []
    notices.update([row(None)], {})
    waiting, = notices.start(True, 3)
    assert waiting.payload() == {"kind": "asks", "notice": "b" * 32, "session": "pane", "question": None,
                                 "title": "Colours", "text": "Waiting for you", "buttons": []}


def test_only_the_offered_choices_of_an_identified_single_question_can_be_answered():
    for pane in [row({k: v for k, v in ASK.items() if k != "id"}), row(dict(ASK, multi=True)),
                 row(dict(ASK, more=1, set=[ASK, ASK])), row(dict(ASK, options=list("abcde"))),
                 row(provider="omp"), row(host="remote", remote_refusal="cannot type")]:
        notices = book()
        notices.update([pane], {})
        post, = notices.start(True, 0)
        assert post.payload()["buttons"] == []
        post.received(["phone"], False, 1)
        assert notices.click(post.id, "phone", 1) is None


def test_failed_post_retries_once_after_thirty_seconds():
    notices = book()
    notices.update([row()], {})
    first, = notices.start(True, 0)
    first.received(["phone"], True, 2)
    assert notices.start(True, 31.999) == []
    assert notices.start(True, 32) == [first]
    first.received([], True, 34)
    assert notices.start(True, 64) == []
    assert notices.click(first.id, "phone", 2).session_id == "pane"


LEFT = {ASK["id"]: "The model was 74% sure, below 80%."}


def test_a_question_the_taskmaster_leaves_goes_out_once_more_and_says_why():
    notices = book()
    notices.update([row()], {})
    first, = notices.start(True, 0)
    first.received(["phone"], False, 0)
    notices.update([row()], {})
    notices.explain(LEFT)
    again, = notices.start(True, 1)
    assert again.payload()["text"] == "Left to you: The model was 74% sure, below 80%.\nChoose"
    assert (again.id, len(again.payload()["buttons"])) == ("a" * 32, 2)
    again.received(["phone"], False, 1)
    notices.update([row()], {})
    notices.explain(LEFT)
    assert notices.start(True, 2) == []
    assert notices.click("a" * 32, "phone", 2).session_id == "pane"


def test_a_question_left_before_or_while_its_first_notice_goes_out_says_why_in_the_next_one():
    notices = book()
    notices.update([row()], {})
    notices.explain(LEFT)
    assert notices.start(False, 0) == []
    only, = notices.start(True, 1)
    assert only.payload()["text"].startswith("Left to you: ")
    only.received(["phone"], False, 1)
    notices.update([row()], {})
    notices.explain(LEFT)
    assert notices.start(True, 2) == []

    notices = book()
    notices.update([row()], {})
    first, = notices.start(True, 0)
    notices.update([row()], {})
    notices.explain(LEFT)
    assert notices.start(True, 1) == []
    first.received(["phone"], False, 2)
    notices.update([row()], {})
    notices.explain(LEFT)
    again, = notices.start(True, 3)
    assert again.payload()["text"].startswith("Left to you: ")


def test_a_long_reason_is_cut_so_the_question_under_it_reaches_the_phone():
    notices = book()
    notices.update([row()], {})
    notices.explain({ASK["id"]: "Claude exited 1:\n" + "x" * 3000})
    post, = notices.start(True, 0)
    assert post.payload()["text"] == "Left to you: Claude exited 1: " + "x" * 182 + "…\nChoose"


def test_a_reason_over_a_question_without_words_says_the_session_waits():
    notices = book()
    notices.update([row(dict(ASK, question=""))], {})
    notices.explain(LEFT)
    post, = notices.start(True, 0)
    assert post.payload()["text"] == "Left to you: The model was 74% sure, below 80%.\nWaiting for you"


def test_a_reason_that_did_not_get_through_is_sent_again_as_a_question_is():
    notices = book()
    notices.update([row()], {})
    first, = notices.start(True, 0)
    first.received([], True, 0)
    assert notices.start(True, 30) == [first]
    first.received(["phone"], False, 30)
    notices.explain(LEFT)
    assert notices.start(True, 31) == [first]
    first.unreachable()
    assert notices.start(True, 32) == [first]
    first.received([], True, 32)
    assert notices.start(True, 61.999) == []
    assert notices.start(True, 62) == [first]
    first.received([], True, 62)
    assert notices.start(True, 93) == []


def finished(at=130, session="pane", **fields):
    return row(None, session, state="idle", unseen=True, idle_since=at, **fields)


def test_two_finished_turns_in_a_shared_conversation_each_post_once():
    notices = book()
    conversations = {"pane": "shared", "second": "shared"}
    panes = [finished(), finished(session="second")]
    notices.update(panes, conversations, ENABLED)
    first, = notices.start(True, 0, last_input=10)
    assert first.payload() == {"kind": "finished", "notice": "a" * 32, "session": "pane", "question": None,
                               "title": "Colours", "text": "Finished", "buttons": []}
    first.received(["phone"], False, 0)
    notices.update(panes[::-1], conversations, ENABLED)
    assert notices.start(True, 1, last_input=10) == []
    notices.update([panes[1]], conversations, ENABLED)
    assert notices.start(True, 2, last_input=10) == []
    notices.update([finished(150, stop_error="Out of credit")], conversations, ENABLED)
    second, = notices.start(True, 20, last_input=10)
    assert second.payload() == {"kind": "finished", "notice": "b" * 32, "session": "pane", "question": None,
                                "title": "Colours", "text": "Turn failed: Out of credit", "buttons": []}


def test_only_turns_after_the_last_input_wait_for_two_minutes_of_inactivity():
    notices = book()
    notices.update([finished(90, "old"), finished(100, "same"), finished(130)], {}, ENABLED)
    assert notices.start(False, 0, last_input=100) == []
    post, = notices.start(True, 90, last_input=100)
    assert post.session_id == "pane"


@pytest.mark.parametrize("later, settings", [
    (finished(), dict(ENABLED, notify=False)),
    (finished(), dict(ENABLED, notify_done=False)),
    (dict(finished(), unseen=False), ENABLED),
    (dict(finished(), state="working"), ENABLED),
])
def test_a_finish_retires_before_departure(later, settings):
    notices = book()
    notices.update([finished()], {}, ENABLED)
    assert notices.due(0)
    notices.update([later], {}, settings)
    assert notices.start(True, 90, last_input=100) == []


def test_a_question_takes_precedence_over_a_finish_and_needs_no_mac_alerts():
    notices = book()
    panes = [finished(), row(session="second", unseen=True)]
    conversations = {"pane": "shared", "second": "shared"}
    notices.update(panes, conversations, ENABLED)
    question, = notices.start(True, 0, last_input=10)
    assert (question.payload()["kind"], question.session_id, question.question) == ("asks", "second", ASK)
    question.unreachable()
    notices.update(panes, conversations, {"notify": False, "notify_done": False})
    assert notices.start(True, 1, last_input=200) == [question]


def test_a_stop_command_and_a_setting_change_keep_the_first_finish_of_the_turn():
    notices = book()
    panes = [finished(130, "sent", turn_started=110), finished(90, "old", turn_started=60)]
    notices.update(panes, {}, ENABLED)
    first, = notices.start(True, 0, last_input=100)
    first.received(["phone"], False, 0)
    notices.update([dict(pane, state="working") for pane in panes], {}, ENABLED)
    rested = [dict(pane, idle_since=150) for pane in panes]
    notices.update(rested, {}, ENABLED)
    after_stop = [item.session_id for item in notices.start(True, 20, last_input=100)]
    notices.update(rested, {}, dict(ENABLED, notify=False))
    notices.update(rested, {}, ENABLED)
    after_switch = [item.session_id for item in notices.start(True, 21, last_input=100)]
    assert (after_stop, after_switch) == ([], [])


def test_remote_finishes_use_the_first_local_sighting_even_when_the_clock_is_skewed(monkeypatch):
    notices = book()
    monkeypatch.setattr("time.time", lambda: 130)
    panes = [finished(10, "behind", host="remote"), finished(900, "ahead", host="remote")]
    notices.update(panes, {}, ENABLED)
    posts = notices.start(True, 0, last_input=100)
    for post in posts:
        post.unreachable()
    monkeypatch.setattr("time.time", lambda: 300)
    notices.update(panes, {}, ENABLED)
    assert ([item.session_id for item in posts], notices.start(True, 170, last_input=150)) == (["behind", "ahead"], [])
