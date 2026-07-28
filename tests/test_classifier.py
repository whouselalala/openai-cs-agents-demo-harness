from app.harness.classifier import RequestClassifier


def test_classifier_simple_query() -> None:
    result = RequestClassifier().classify("我的航班几点起飞？")
    assert result.request_kind == "simple"
    assert result.requires_write is False


def test_classifier_complex_high_risk() -> None:
    result = RequestClassifier().classify(
        "航班延误导致错过转机，请改签最早航班，安排酒店和餐食，并调整前排座位。"
    )
    assert result.request_kind == "complex"
    assert result.risk_level == "high"
    assert result.requires_write is True
    assert {"rebook", "seat", "compensation", "disruption"}.issubset(result.intents)


def test_classifier_out_of_scope() -> None:
    result = RequestClassifier().classify("请写一首关于草莓的诗。")
    assert result.request_kind == "out_of_scope"
