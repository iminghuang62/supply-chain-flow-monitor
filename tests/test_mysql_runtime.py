"""Socket isolation and cleanup across platforms, without starting MySQL."""

from unittest.mock import MagicMock,patch
import unittest

from pipeline.mysql_runtime import isolated_mysql_socket


class MysqlSocketTests(unittest.TestCase):
    def temporary(self,name):
        context=MagicMock()
        context.__enter__.return_value=name
        context.__exit__.return_value=False
        return context

    def test_windows_named_pipe_names_are_unique_and_do_not_use_mysql_default(self):
        with patch('pipeline.mysql_runtime.tempfile.TemporaryDirectory') as temporary:
            with isolated_mysql_socket('win32') as first,isolated_mysql_socket('win32') as second:
                self.assertNotEqual(first,second)
                self.assertTrue(first.startswith('scfm_mysql_'))
                self.assertNotEqual(first,'MySQL')
                self.assertNotIn('/',first)
            temporary.assert_not_called()

    def test_macos_uses_short_private_tmp_path_not_long_tmpdir_or_repository(self):
        context=self.temporary('/tmp/scfm-mysql-a1b2c3')
        with patch.dict('os.environ',{'TMPDIR':'/very/long/path/'*30}),patch('pipeline.mysql_runtime.tempfile.TemporaryDirectory',return_value=context) as factory:
            with isolated_mysql_socket('darwin') as name:
                self.assertEqual(name,'/tmp/scfm-mysql-a1b2c3/mysql.sock')
                self.assertLessEqual(len(name.encode()),100)
                self.assertNotEqual(name,'/tmp/mysql.sock')
                context.__exit__.assert_not_called()
            self.assertEqual(factory.call_args.kwargs['dir'],'/tmp')
            context.__exit__.assert_called_once()

    def test_two_posix_servers_do_not_share_a_socket(self):
        with patch('pipeline.mysql_runtime.tempfile.TemporaryDirectory',side_effect=[self.temporary('/tmp/server1'),self.temporary('/tmp/server2')]):
            with isolated_mysql_socket('darwin') as first,isolated_mysql_socket('linux') as second:
                self.assertNotEqual(first,second)

    def test_socket_directory_is_cleaned_up_after_server_body_failure(self):
        context=self.temporary('/tmp/server')
        with patch('pipeline.mysql_runtime.tempfile.TemporaryDirectory',return_value=context):
            with self.assertRaisesRegex(RuntimeError,'server failed'):
                with isolated_mysql_socket('darwin'):
                    raise RuntimeError('server failed')
        self.assertIs(context.__exit__.call_args.args[0],RuntimeError)

    def test_too_long_socket_path_fails_with_cleanup(self):
        context=self.temporary('/tmp/'+'a'*101)
        with patch('pipeline.mysql_runtime.tempfile.TemporaryDirectory',return_value=context):
            with self.assertRaisesRegex(ValueError,'length limit'):
                with isolated_mysql_socket('darwin'):self.fail('An overlong socket must not be yielded.')
        context.__exit__.assert_called_once()

    def test_experiment_wrapper_keeps_private_socket_alive_until_run_returns(self):
        from experiments import physical_design
        context=self.temporary('/tmp/private/mysql.sock')
        def run(binary,refine,name):
            context.__exit__.assert_not_called()
            self.assertEqual((binary,refine,name),('mysqld',True,'/tmp/private/mysql.sock'))
            return 'done'
        with patch.object(physical_design,'isolated_mysql_socket',return_value=context),patch.object(physical_design,'_run_lab',side_effect=run):
            self.assertEqual(physical_design.run_lab('mysqld',refine=True),'done')
        context.__exit__.assert_called_once()


if __name__=='__main__':unittest.main()
