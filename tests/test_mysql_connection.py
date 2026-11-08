"""Offline tests for the connection contract and source timestamp conversion."""

from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import Mock, patch

from pipeline.mysql_connection import connect_project_database, mysql_utc


class MySQLConnectionTests(unittest.TestCase):
    def setUp(self):
        self.settings = {"MYSQL_HOST": "127.0.0.1", "MYSQL_PORT": "3306",
                         "MYSQL_DATABASE": "supplychain", "MYSQL_USER": "test_only",
                         "MYSQL_PASSWORD": "synthetic-test-password"}

    def test_connections_establish_utc_and_explicit_transactions(self):
        connection = Mock()
        with patch("pipeline.mysql_connection.mysql.connector.connect", return_value=connection) as connect:
            self.assertIs(connect_project_database(settings=self.settings), connection)
        self.assertEqual(connect.call_args.kwargs["time_zone"], "+00:00")
        self.assertFalse(connect.call_args.kwargs["autocommit"])
        self.assertEqual(connect.call_args.kwargs["port"], 3306)
        self.assertNotIn("unix_socket", connect.call_args.kwargs)

    def test_explicit_local_socket_supported(self):
        with patch("pipeline.mysql_connection.mysql.connector.connect") as connect:
            connect_project_database(settings=self.settings, unix_socket="/tmp/test-only.sock")
        self.assertEqual(connect.call_args.kwargs["unix_socket"], "/tmp/test-only.sock")

    def test_invalid_settings_fail_before_connect_and_do_not_echo_values(self):
        for changes in ({"MYSQL_USER": ""}, {"MYSQL_PASSWORD": ""}, {"MYSQL_PORT": "secret-invalid-port"},
                        {"MYSQL_PORT": "0"}, {"MYSQL_PORT": "65536"}):
            with self.subTest(changes=changes), patch("pipeline.mysql_connection.mysql.connector.connect") as connect:
                with self.assertRaises(ValueError) as error:
                    connect_project_database(settings={**self.settings, **changes})
                connect.assert_not_called()
                self.assertNotIn("secret-invalid-port", str(error.exception))

    def test_aware_timestamp_is_converted_before_mysql_storage(self):
        source = datetime(2026, 11, 7, 18, 30, 20, 123456, tzinfo=timezone(timedelta(hours=-8)))
        self.assertEqual(mysql_utc(source), datetime(2026, 11, 8, 2, 30, 20, 123456))
        self.assertIsNone(mysql_utc(source).tzinfo)
        self.assertEqual(mysql_utc(source.astimezone(timezone.utc)), mysql_utc(source))

    def test_naive_or_unparsed_timestamps_are_rejected(self):
        for value in (datetime(2026, 11, 7), "0", "2026-11-07", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                mysql_utc(value)


if __name__ == "__main__":
    unittest.main()
