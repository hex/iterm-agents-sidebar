# ABOUTME: Exercises standing phone notices across rebuilds, delayed departures and replacement questions.
# ABOUTME: A submission in flight is distinct from a gateway acknowledgement.
from phone_push import Notices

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
    assert first.payload() == {"notice": "a" * 32, "session": "pane", "question": "1" * 32, "title": "Colours",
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
    assert waiting.payload() == {"notice": "b" * 32, "session": "pane", "question": None,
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
