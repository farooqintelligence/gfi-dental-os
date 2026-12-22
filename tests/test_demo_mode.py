import asyncio
import os
import unittest
from decimal import Decimal
from unittest.mock import patch

from app.core.config import demo_mode_enabled
from app.services.ai_service import process_inbound_call
from app.services.claims_service import audit_claim
from app.services.ecah_service import execute_ecah_agents


class DemoModeTests(unittest.TestCase):
    def test_demo_configuration_rejects_production(self):
        with patch.dict(os.environ, {"APP_ENV": "production", "DEMO_MODE": "true"}):
            with self.assertRaisesRegex(RuntimeError, "not allowed"):
                demo_mode_enabled()

    def test_demo_workflows_return_labeled_results_without_external_calls(self):
        with patch.dict(os.environ, {"APP_ENV": "test", "DEMO_MODE": "true"}):
            claim = asyncio.run(
                audit_claim(
                    clinic_id=1,
                    patient_treatment_description="Synthetic demo",
                    procedure_codes=["D0120"],
                    insurance_provider_rules="Synthetic rule",
                    regional_tariffs={"D0120": Decimal("75.00")},
                )
            )
            agents, execution_time = asyncio.run(
                execute_ecah_agents(1, {"reported_context": "synthetic demo"})
            )
            call = asyncio.run(
                process_inbound_call(
                    clinic_id=1,
                    clinic_name="Synthetic Demo Clinic",
                    spoken_utterance="I need to book an appointment",
                )
            )

        self.assertEqual(claim["claim_validity_status"], "PENDING_DOCS")
        self.assertIn("DEMO MODE", claim["compliance_notes"][0])
        self.assertEqual(execution_time, 0)
        self.assertTrue(all(agent["status"] == "simulated" for agent in agents))
        self.assertTrue(all(agent["output"]["demo_mode"] for agent in agents))
        self.assertEqual(call["intent"], "BOOKING")
        self.assertIn("No appointment has been booked", call["voice_response"])


if __name__ == "__main__":
    unittest.main()
