"""Verification tests for pytest session isolation from .env and Supabase."""
import os
import unittest

import dotenv
import pytest

from app.core.database import SQLALCHEMY_DATABASE_URL
import socket


class PytestIsolationTests(unittest.TestCase):
    def test_environment_is_forced_to_isolated_sqlite(self):
        self.assertEqual(os.environ.get("_GFI_PYTEST_BOOTSTRAPPED"), "1")
        self.assertEqual(os.environ.get("APP_ENV"), "test")
        self.assertTrue(SQLALCHEMY_DATABASE_URL.startswith("sqlite:///"))
        self.assertIn("gfi-pytest-isolated-", SQLALCHEMY_DATABASE_URL)
        self.assertNotIn("supabase", SQLALCHEMY_DATABASE_URL.lower())
        self.assertNotIn("gfi_dental_demo.db", SQLALCHEMY_DATABASE_URL)
        self.assertEqual(os.environ.get("ALLOW_EXTERNAL_AI_DATA_EGRESS"), "false")

    def test_dotenv_is_neutralized_during_pytest(self):
        self.assertFalse(dotenv.load_dotenv())

    def test_supabase_socket_guard_is_active(self):
        self.assertEqual(socket.getaddrinfo.__name__, "_guarded_getaddrinfo")
        self.assertEqual(socket.create_connection.__name__, "_guarded_create_connection")

    @pytest.mark.postgres
    def test_postgres_marker_is_guarded_by_test_database_url(self):
        test_url = os.environ.get("TEST_DATABASE_URL", "")
        self.assertTrue(test_url.startswith(("postgres://", "postgresql://", "postgresql+")))
