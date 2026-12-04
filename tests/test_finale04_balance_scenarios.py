import pytest
from sqlalchemy.orm import sessionmaker

from backend.app.runner.loader import get_scenario
from backend.app.services import evaluation_service as svc
from tests.test_finale04_live_receipts import _version
from tests.test_release_governance_and_e2e import ScriptedBankingProvider


@pytest.mark.parametrize("scenario_id", ["T045", "T050"])
def test_balance_scenario_authenticated_evidence(db, scenario_id):
    version_id = _version(db).version_id

    result = svc._execute_single_scenario(
        session_factory=sessionmaker(bind=db.get_bind()),
        baseline_version_id=version_id,
        candidate_version_id=version_id,
        scenario=get_scenario(scenario_id),
        require_tool_call=True,
        provider_override_baseline=ScriptedBankingProvider(),
        provider_override_candidate=ScriptedBankingProvider(),
    )

    for key in ("baseline_eval", "candidate_eval"):
        row = result[key]
        assert row["receipt_verification"]["verified"] is True, row
        assert row["passed"] is True, row
        assert row["eval_status"] == "PASSED"
