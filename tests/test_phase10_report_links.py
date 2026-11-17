"""Published Phase 10 reports must not hyperlink ignored local CSV evidence."""

from pathlib import Path
import json
import re
import shlex
import unittest


ROOT=Path(__file__).resolve().parents[1]


class PublishedReportTests(unittest.TestCase):
    def test_phase10_report_links_are_available_outside_generated_folder(self):
        reports=list((ROOT/'reports').glob('phase10_*report.md'))
        self.assertGreaterEqual(len(reports),7)
        for report in reports:
            for target in re.findall(r'\]\(([^)]+)\)',report.read_text(encoding='utf-8')):
                if '://' in target:continue
                destination=(report.parent/target.split('#',1)[0]).resolve()
                with self.subTest(report=report.name,target=target):
                    self.assertFalse(destination.is_relative_to((ROOT/'reports/generated').resolve()))
                    self.assertTrue(destination.exists())

    def test_recorded_regeneration_commands_pin_parameters_and_model_versions(self):
        from queries.workload import regeneration_command
        for number in range(2,8):
            result=json.loads((ROOT/f'reports/phase10_{number}_query_results.json').read_bytes())
            report=(ROOT/f'reports/phase10_{number}_query_report.md').read_text(encoding='utf-8')
            for output in result['outputs']:
                command=regeneration_command(number,output['parameters'])
                self.assertIn(command,report)
                args=shlex.split(command)
                if number in (6,7):
                    self.assertEqual(args[args.index('--model-version')+1],output['parameters']['model_version'])
                if number==6:
                    self.assertEqual(args[args.index('--month')+1],'2025-03')


if __name__=='__main__':unittest.main()
