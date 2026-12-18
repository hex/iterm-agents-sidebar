# ABOUTME: Checks the per-phone queue of decision 7 that the sender drives: the 500 ms age drop, the catching_up notice
# ABOUTME: at the head of the emptied queue, and nothing relayed after a drop until the next keyframe; and the budget on
# ABOUTME: bytes the phone has not yet echoed.
import pytest

from phone_queue import AGE_BOUND_NS, CatchingUp, Outstanding, PhoneQueue, Unit

MS = 1_000_000


def unit(seq, keyframe=False, at=0):
    return Unit(seq=seq, frame=seq % 300, keyframe=keyframe, data=b"x" * 10, queued_at=at)


def test_the_bound_is_500_ms():
    assert AGE_BOUND_NS == 500 * MS


def test_a_unit_taken_at_exactly_the_bound_is_relayed():
    queue = PhoneQueue()
    queue.offer(unit(0, keyframe=True, at=0), now=0)
    assert queue.take(now=500 * MS) == unit(0, keyframe=True, at=0)
    assert queue.take(now=500 * MS) is None


def test_a_unit_older_than_the_bound_is_dropped_with_every_unit_behind_it():
    queue = PhoneQueue()
    queue.offer(unit(7, keyframe=True, at=0), now=0)
    queue.offer(unit(8, at=100 * MS), now=100 * MS)
    queue.offer(unit(9, at=200 * MS), now=200 * MS)
    assert queue.take(now=500 * MS + 1) == CatchingUp(first_dropped=7)
    assert queue.take(now=500 * MS + 1) is None
    assert queue.dropped == [7, 8, 9]


def test_the_drop_also_happens_when_a_unit_is_offered_behind_a_stale_head():
    queue = PhoneQueue()
    queue.offer(unit(1, keyframe=True, at=0), now=0)
    queue.offer(unit(2, at=600 * MS), now=600 * MS)
    assert queue.take(now=600 * MS) == CatchingUp(first_dropped=1)
    assert queue.take(now=600 * MS) is None
    assert queue.dropped == [1]
    assert queue.skipped == [2]


def test_after_a_drop_nothing_is_relayed_until_a_keyframe_and_the_keyframe_resumes():
    queue = PhoneQueue()
    queue.offer(unit(1, keyframe=True, at=0), now=0)
    assert queue.take(now=501 * MS) == CatchingUp(first_dropped=1)
    queue.offer(unit(2, at=510 * MS), now=510 * MS)
    queue.offer(unit(3, at=520 * MS), now=520 * MS)
    assert queue.take(now=520 * MS) is None
    queue.offer(unit(4, keyframe=True, at=530 * MS), now=530 * MS)
    queue.offer(unit(5, at=540 * MS), now=540 * MS)
    assert queue.take(now=540 * MS) == unit(4, keyframe=True, at=530 * MS)
    assert queue.take(now=540 * MS) == unit(5, at=540 * MS)
    assert queue.skipped == [2, 3]


def test_the_notice_goes_before_a_keyframe_offered_while_it_waits():
    queue = PhoneQueue()
    queue.offer(unit(1, keyframe=True, at=0), now=0)
    queue.offer(unit(2, keyframe=True, at=600 * MS), now=600 * MS)
    assert queue.take(now=600 * MS) == CatchingUp(first_dropped=1)
    assert queue.take(now=600 * MS) == unit(2, keyframe=True, at=600 * MS)


def test_a_second_drop_before_the_notice_is_taken_keeps_one_notice_naming_the_first():
    queue = PhoneQueue()
    queue.offer(unit(1, keyframe=True, at=0), now=0)
    queue.offer(unit(2, keyframe=True, at=600 * MS), now=600 * MS)
    queue.offer(unit(3, at=1200 * MS), now=1200 * MS)
    assert queue.take(now=1200 * MS) == CatchingUp(first_dropped=1)
    assert queue.take(now=1200 * MS) is None
    assert queue.dropped == [1, 2]
    assert queue.skipped == [3]


def test_a_queue_resumed_at_a_keyframe_can_fall_behind_again():
    queue = PhoneQueue()
    queue.offer(unit(1, keyframe=True, at=0), now=0)
    assert queue.take(now=501 * MS) == CatchingUp(first_dropped=1)
    queue.offer(unit(2, keyframe=True, at=600 * MS), now=600 * MS)
    assert queue.take(now=600 * MS) == unit(2, keyframe=True, at=600 * MS)
    queue.offer(unit(3, at=700 * MS), now=700 * MS)
    assert queue.take(now=1201 * MS) == CatchingUp(first_dropped=3)


def test_expire_drops_a_stale_head_while_the_writer_waits():
    queue = PhoneQueue()
    queue.offer(unit(1, keyframe=True, at=0), now=0)
    queue.expire(now=501 * MS)
    assert queue.dropped == [1]
    assert queue.head_age(now=501 * MS) is None
    assert queue.take(now=501 * MS) == CatchingUp(first_dropped=1)


def test_head_age_bytes_and_length_describe_the_units_waiting():
    queue = PhoneQueue()
    assert queue.head_age(now=0) is None
    queue.offer(unit(1, keyframe=True, at=0), now=0)
    queue.offer(unit(2, at=100 * MS), now=100 * MS)
    assert queue.head_age(now=300 * MS) == 300 * MS
    assert queue.waiting_units() == 2
    assert queue.waiting_bytes() == 20


def test_a_unit_larger_than_the_budget_goes_out_alone():
    outstanding = Outstanding(budget=32768)
    assert outstanding.admits()
    outstanding.sent(0, 90458)
    assert outstanding.bytes == 90458
    assert not outstanding.admits()


def test_units_go_out_until_the_budget_is_reached_and_an_echo_lets_the_next_through():
    outstanding = Outstanding(budget=100)
    outstanding.sent(1, 60)
    assert outstanding.admits()
    outstanding.sent(2, 40)
    assert outstanding.bytes == 100
    assert not outstanding.admits()
    outstanding.acknowledged(1)
    assert outstanding.bytes == 40
    assert outstanding.admits()
    outstanding.acknowledged(2)
    assert outstanding.bytes == 0


def test_an_echo_for_a_unit_never_sent_or_echoed_twice_raises_naming_its_seq():
    outstanding = Outstanding(budget=100)
    with pytest.raises(ValueError, match="unit 7 "):
        outstanding.acknowledged(7)
    outstanding.sent(8, 30)
    outstanding.acknowledged(8)
    with pytest.raises(ValueError, match="unit 8 "):
        outstanding.acknowledged(8)
    assert outstanding.bytes == 0


def test_a_unit_sent_twice_raises_naming_its_seq():
    outstanding = Outstanding(budget=100)
    outstanding.sent(3, 30)
    with pytest.raises(ValueError, match="unit 3 "):
        outstanding.sent(3, 30)
    assert outstanding.bytes == 30


def test_a_budget_must_be_above_zero():
    with pytest.raises(ValueError, match="budget of 0 bytes"):
        Outstanding(budget=0)
    with pytest.raises(ValueError, match="budget of -1 bytes"):
        Outstanding(budget=-1)
