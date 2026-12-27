from netcanvas.core.events import EventHub


def test_subscribe_emit_unsubscribe():
    hub, seen = EventHub(), []
    stop = hub.subscribe("x", seen.append)
    hub.emit("x", 1)
    stop()
    stop()
    hub.emit("x", 2)
    assert seen == [1]


def test_failing_subscriber_does_not_stop_the_others():
    hub, seen = EventHub(), []
    hub.subscribe("x", lambda: 1 / 0)
    hub.subscribe("x", lambda: seen.append(1))
    hub.emit("x")
    assert seen == [1]
