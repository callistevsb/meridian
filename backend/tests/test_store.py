from backend.engine.store import Store


def test_orders_flags_events_roundtrip(tmp_path):
    st = Store(tmp_path / "t.sqlite")
    st.set_flag("killed", False)
    assert st.get_flag("killed") is False and st.get_flag("missing", 7) == 7
    st.add_order(client_order_id="manual-1", source="manual", symbol="SPY", side="buy", qty=5,
                 order_type="market", time_in_force="day", status="submitted")  # fmt: skip
    assert len(st.orders(open_only=True)) == 1
    st.update_order("manual-1", status="filled", filled_qty=5, filled_avg_price=500.0,
                    filled_at="2026-12-10T15:00:00+00:00")  # fmt: skip
    assert st.orders(open_only=True) == []
    assert st.filled()[0]["filled_avg_price"] == 500.0
    st.event("kill", "test")
    assert st.events()[0]["kind"] == "kill"
    st.add_decision("t", "s", "SPY", 1.0, "none", {"rsi2": 50}, True)
    assert st.decisions("s")[0]["info"]["rsi2"] == 50
