import pytest

from navigator import safety


@pytest.mark.parametrize("text", ["1234 5678 9012", "1234-5678-9012", "123456789012", "१२३४ ५६७८ ९०१२"])
def test_aadhaar_is_masked_to_last_four(text):
    masked = safety.mask_aadhaar(f"my aadhaar is {text} ok")
    assert "XXXX XXXX 9012" in masked
    assert "5678" not in masked


def test_longer_numbers_are_not_mistaken_for_aadhaar():
    assert safety.mask_aadhaar("account 12345678901234") == "account 12345678901234"


def test_audit_log_never_stores_full_aadhaar():
    safety.audit("answer", "citizen", text="1234 5678 9012")
    assert "5678" not in str(safety.read_audit())


def test_nothing_is_sent_without_approval():
    sent = []
    queue = safety.ApprovalQueue()
    item = queue.submit("Sunita", "hello")
    with pytest.raises(safety.NotApproved):
        queue.send(item, lambda to, text: sent.append(text))
    assert sent == []


def test_rejected_message_is_never_sent():
    queue = safety.ApprovalQueue()
    item = queue.submit("Sunita", "hello")
    queue.decide(item, False, "Shubhra")
    with pytest.raises(safety.NotApproved):
        queue.send(item, lambda to, text: None)


def test_approved_message_is_sent_and_audited_with_volunteer():
    sent = []
    queue = safety.ApprovalQueue()
    item = queue.submit("Sunita", "hello")
    queue.decide(item, True, "Shubhra")
    queue.send(item, lambda to, text: sent.append((to, text)))
    assert sent == [("Sunita", "hello")]
    actions = [(e["action"], e["actor"]) for e in safety.read_audit()]
    assert ("approve", "Shubhra") in actions and ("send", "system") in actions


def test_approval_needs_a_volunteer_name():
    queue = safety.ApprovalQueue()
    item = queue.submit("Sunita", "hello")
    with pytest.raises(ValueError):
        queue.decide(item, True, "  ")


def test_pause_blocks_even_approved_messages():
    sent = []
    queue = safety.ApprovalQueue()
    item = queue.submit("Sunita", "hello")
    queue.decide(item, True, "Shubhra")
    safety.pause("volunteer")
    with pytest.raises(safety.Paused):
        queue.send(item, lambda to, text: sent.append(text))
    assert sent == []
    safety.resume("volunteer")
    queue.send(item, lambda to, text: sent.append(text))
    assert sent == ["hello"]


def test_queued_text_is_masked():
    queue = safety.ApprovalQueue()
    item = queue.submit("Sunita", "Aadhaar 1234 5678 9012")
    assert queue.get(item)["text"] == "Aadhaar XXXX XXXX 9012"
