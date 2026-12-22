import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy.orm import sessionmaker

from app.workforce.database import WorkforceBase, create_workforce_engine
from app.workforce.handlers import handler_registry
from app.workforce.permissions import (
    decide_task_approval,
    grant_agent_permission,
    revoke_agent_permission,
)
from app.workforce.registry import create_agent, list_agents, set_agent_enabled
from app.workforce.task_ledger import (
    cancel_task,
    create_task,
    get_task,
    list_tasks,
)


class WorkforceLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory(
            prefix="gfi-workforce-ledger-"
        )
        database_path = Path(self.temporary_directory.name) / "workforce.db"
        self.engine = create_workforce_engine(f"sqlite:///{database_path}")
        WorkforceBase.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine)
        self.database = self.session_factory()
        self.agent = create_agent(
            self.database,
            clinic_id=42,
            agent_key="local.echo",
            display_name="Local Echo",
            role="task_executor",
            instructions="Return the provided structured input.",
        )
        self.database.commit()

    def tearDown(self):
        self.database.close()
        self.engine.dispose()
        self.temporary_directory.cleanup()

    def test_agent_registry_persists_and_can_be_disabled(self):
        self.assertEqual(list_agents(self.database, clinic_id=42), [self.agent])
        disabled = set_agent_enabled(
            self.database,
            agent_id=self.agent.id,
            clinic_id=42,
            enabled=False,
        )
        self.database.commit()
        self.assertFalse(disabled.is_enabled)
        self.assertEqual(list_agents(self.database, clinic_id=42), [])
        self.assertEqual(
            len(list_agents(self.database, clinic_id=42, include_disabled=True)),
            1,
        )

    def test_task_ledger_persists_parent_child_links_and_root_id(self):
        root = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={"message": "root"},
        )
        child = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={"message": "child"},
            parent_id=root.id,
        )
        self.database.commit()

        self.assertEqual(root.root_task_id, root.id)
        self.assertEqual(child.parent_id, root.id)
        self.assertEqual(child.root_task_id, root.id)
        self.assertEqual(child.depth, 1)
        self.assertEqual(get_task(self.database, task_id=root.id, clinic_id=42), root)
        self.assertIsNone(get_task(self.database, task_id=root.id, clinic_id=99))
        self.assertEqual(
            [task.id for task in list_tasks(self.database, clinic_id=42)],
            [child.id, root.id],
        )

    def test_agent_and_task_records_survive_session_restart(self):
        task = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={"message": "persistent"},
        )
        task_id = task.id
        agent_id = self.agent.id
        self.database.commit()
        self.database.close()

        self.database = self.session_factory()
        restored = get_task(self.database, task_id=task_id, clinic_id=42)
        self.assertIsNotNone(restored)
        self.assertEqual(restored.input_data, {"message": "persistent"})
        self.assertEqual(restored.agent.agent_key, "local.echo")
        self.assertEqual(restored.agent.id, agent_id)

    def test_task_rejects_unknown_handlers_and_disabled_agents(self):
        with self.assertRaisesRegex(ValueError, "Unknown task handler"):
            create_task(
                self.database,
                clinic_id=42,
                requested_by="user-7",
                agent_id=self.agent.id,
                handler_key="unregistered.handler",
                input_data={},
            )

        set_agent_enabled(
            self.database,
            agent_id=self.agent.id,
            clinic_id=42,
            enabled=False,
        )
        self.database.commit()
        with self.assertRaisesRegex(LookupError, "Enabled agent"):
            create_task(
                self.database,
                clinic_id=42,
                requested_by="user-7",
                agent_id=self.agent.id,
                handler_key="local.echo",
                input_data={},
            )

    def test_task_rejects_other_clinics_parent_and_oversized_input(self):
        other_clinic_agent = create_agent(
            self.database,
            clinic_id=99,
            agent_key="other-clinic",
            display_name="Other Clinic",
            role="task_executor",
            instructions="Isolated test agent.",
        )
        root = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={},
        )
        self.database.commit()

        with self.assertRaisesRegex(LookupError, "Parent task"):
            create_task(
                self.database,
                clinic_id=99,
                requested_by="user-8",
                agent_id=other_clinic_agent.id,
                handler_key="local.echo",
                input_data={},
                parent_id=root.id,
            )
        with self.assertRaisesRegex(ValueError, "16 KiB"):
            create_task(
                self.database,
                clinic_id=42,
                requested_by="user-7",
                agent_id=self.agent.id,
                handler_key="local.echo",
                input_data={"large": "x" * 17_000},
            )

    def test_delegation_limits_enforce_depth_fanout_and_total_descendants(self):
        root = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={},
        )
        self.database.commit()

        with patch.dict(
            os.environ,
            {
                "GFI_WORKFORCE_MAX_RECURSION_DEPTH": "1",
                "GFI_WORKFORCE_MAX_CHILDREN_PER_PARENT": "2",
                "GFI_WORKFORCE_MAX_DESCENDANTS_PER_ROOT": "3",
            },
            clear=False,
        ):
            child = create_task(
                self.database,
                clinic_id=42,
                requested_by="user-7",
                agent_id=self.agent.id,
                handler_key="local.echo",
                input_data={},
                parent_id=root.id,
            )
            create_task(
                self.database,
                clinic_id=42,
                requested_by="user-7",
                agent_id=self.agent.id,
                handler_key="local.echo",
                input_data={},
                parent_id=root.id,
            )
            self.database.commit()
            with self.assertRaisesRegex(ValueError, "children per parent"):
                create_task(
                    self.database,
                    clinic_id=42,
                    requested_by="user-7",
                    agent_id=self.agent.id,
                    handler_key="local.echo",
                    input_data={},
                    parent_id=root.id,
                )
            with self.assertRaisesRegex(ValueError, "delegation depth"):
                create_task(
                    self.database,
                    clinic_id=42,
                    requested_by="user-7",
                    agent_id=self.agent.id,
                    handler_key="local.echo",
                    input_data={},
                    parent_id=child.id,
                )

        with patch.dict(
            os.environ,
            {
                "GFI_WORKFORCE_MAX_RECURSION_DEPTH": "3",
                "GFI_WORKFORCE_MAX_CHILDREN_PER_PARENT": "5",
                "GFI_WORKFORCE_MAX_DESCENDANTS_PER_ROOT": "2",
            },
            clear=False,
        ):
            other_clinic_agent = create_agent(
                self.database,
                clinic_id=43,
                agent_key="clinic-43-echo",
                display_name="Clinic 43 Echo",
                role="task_executor",
                instructions="Echo structured task inputs.",
            )
            root_again = create_task(
                self.database,
                clinic_id=43,
                requested_by="user-9",
                agent_id=other_clinic_agent.id,
                handler_key="local.echo",
                input_data={},
            )
            first = create_task(
                self.database,
                clinic_id=43,
                requested_by="user-9",
                agent_id=other_clinic_agent.id,
                handler_key="local.echo",
                input_data={},
                parent_id=root_again.id,
            )
            create_task(
                self.database,
                clinic_id=43,
                requested_by="user-9",
                agent_id=other_clinic_agent.id,
                handler_key="local.echo",
                input_data={},
                parent_id=root_again.id,
            )
            self.database.commit()
            with self.assertRaisesRegex(ValueError, "descendants per root"):
                create_task(
                    self.database,
                    clinic_id=43,
                    requested_by="user-9",
                    agent_id=other_clinic_agent.id,
                    handler_key="local.echo",
                    input_data={},
                    parent_id=first.id,
                )

    def test_privileged_task_requires_grant_and_human_approval(self):
        handler_registry.register(
            "test.privileged",
            lambda input_data: {"accepted": True},
            required_permission="reports.export",
            replace=True,
        )
        agent = create_agent(
            self.database,
            clinic_id=42,
            agent_key="test.privileged-agent",
            display_name="Privileged Test Agent",
            role="reporting",
            instructions="Prepare approved reports.",
            capabilities=["reports.export"],
        )
        self.database.commit()

        with self.assertRaisesRegex(PermissionError, "lacks permission"):
            create_task(
                self.database,
                clinic_id=42,
                requested_by="requester",
                agent_id=agent.id,
                handler_key="test.privileged",
                input_data={},
            )

        grant_agent_permission(
            self.database,
            agent_id=agent.id,
            clinic_id=42,
            permission="reports.export",
            requires_approval=True,
        )
        task = create_task(
            self.database,
            clinic_id=42,
            requested_by="requester",
            agent_id=agent.id,
            handler_key="test.privileged",
            input_data={},
        )
        self.database.commit()
        self.assertEqual(task.status, "awaiting_approval")
        self.assertEqual(len(task.approvals), 1)

        with self.assertRaisesRegex(PermissionError, "cannot approve"):
            decide_task_approval(
                self.database,
                task_id=task.id,
                clinic_id=42,
                decided_by="requester",
                approved=True,
            )
        with self.assertRaisesRegex(LookupError, "Task not found"):
            decide_task_approval(
                self.database,
                task_id=task.id,
                clinic_id=99,
                decided_by="reviewer",
                approved=True,
            )

        approval = decide_task_approval(
            self.database,
            task_id=task.id,
            clinic_id=42,
            decided_by="reviewer",
            approved=True,
            reason="Approved for the current clinic.",
        )
        self.database.commit()
        self.assertEqual(approval.status, "approved")
        self.assertEqual(approval.decided_by, "reviewer")
        self.assertEqual(task.status, "pending")

    def test_rejected_privileged_task_is_terminal(self):
        handler_registry.register(
            "test.rejected",
            lambda input_data: {"accepted": True},
            required_permission="tasks.delete",
            replace=True,
        )
        agent = create_agent(
            self.database,
            clinic_id=42,
            agent_key="test.rejected-agent",
            display_name="Reject Test Agent",
            role="maintenance",
            instructions="Request a privileged operation.",
            capabilities=["tasks.delete"],
        )
        grant_agent_permission(
            self.database,
            agent_id=agent.id,
            clinic_id=42,
            permission="tasks.delete",
            requires_approval=True,
        )
        task = create_task(
            self.database,
            clinic_id=42,
            requested_by="requester",
            agent_id=agent.id,
            handler_key="test.rejected",
            input_data={},
        )
        approval = decide_task_approval(
            self.database,
            task_id=task.id,
            clinic_id=42,
            decided_by="reviewer",
            approved=False,
            reason="Not authorized.",
        )
        self.database.commit()

        self.assertEqual(approval.status, "rejected")
        self.assertEqual(task.status, "rejected")
        with self.assertRaisesRegex(ValueError, "not awaiting approval"):
            decide_task_approval(
                self.database,
                task_id=task.id,
                clinic_id=42,
                decided_by="reviewer-2",
                approved=True,
            )

    def test_agent_permission_can_be_revoked_with_clinic_scope(self):
        agent = create_agent(
            self.database,
            clinic_id=42,
            agent_key="test.permission-revoke",
            display_name="Permission Revoke Test Agent",
            role="reporting",
            instructions="Use a permission that can be revoked.",
            capabilities=["reports.export"],
        )
        grant_agent_permission(
            self.database,
            agent_id=agent.id,
            clinic_id=42,
            permission="reports.export",
            requires_approval=False,
        )
        with self.assertRaisesRegex(LookupError, "Agent permission"):
            revoke_agent_permission(
                self.database,
                agent_id=agent.id,
                clinic_id=99,
                permission="reports.export",
            )
        grant = revoke_agent_permission(
            self.database,
            agent_id=agent.id,
            clinic_id=42,
            permission="reports.export",
        )
        self.database.commit()
        self.assertFalse(grant.is_granted)

    def test_cancelling_parent_cancels_its_nonterminal_descendants(self):
        root = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={},
        )
        child = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={},
            parent_id=root.id,
        )
        grandchild = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={},
            parent_id=child.id,
        )
        sibling = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={},
            parent_id=root.id,
        )
        self.database.commit()

        cancel_task(
            self.database,
            task_id=child.id,
            clinic_id=42,
            cancelled_by="user-7",
        )
        self.database.commit()

        self.database.refresh(child)
        self.database.refresh(grandchild)
        self.database.refresh(sibling)
        self.assertEqual(child.status, "cancelled")
        self.assertEqual(grandchild.status, "cancelled")
        self.assertEqual(sibling.status, "pending")

    def test_completed_parent_can_cancel_active_descendants(self):
        root = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={},
        )
        child = create_task(
            self.database,
            clinic_id=42,
            requested_by="user-7",
            agent_id=self.agent.id,
            handler_key="local.echo",
            input_data={},
            parent_id=root.id,
        )
        root.status = "completed"
        self.database.commit()

        cancel_task(
            self.database,
            task_id=root.id,
            clinic_id=42,
            cancelled_by="user-7",
        )
        self.database.commit()

        self.database.refresh(root)
        self.database.refresh(child)
        self.assertEqual(root.status, "completed")
        self.assertEqual(child.status, "cancelled")


if __name__ == "__main__":
    unittest.main()
