import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from br_cnpj_validation_claim_audit.audit import audit, claims, evidence, prose

class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Brazilian CNPJ', 'Brazil CNPJ', 'BR CNPJ', 'CNPJ validation'):
            self.assertEqual(claims('We validate ' + subject), (True, False))
            self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims(prose('```\nvalidate BR CNPJ\n```\n~~~\ncheck CNPJ\n~~~')), (False, False))
        self.assertEqual(claims('We validate company identifier'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.br.cnpj\nstdnum.br.cnpj.validate(x)', 'import stdnum.br.cnpj as c\nc.is_valid(x)', 'from stdnum.br import cnpj as c\nc.validate(x)', 'from stdnum.br.cnpj import validate as v\nv(x)', 'validate_br_cnpj(x)', 'is_valid_br_cnpj(x)', 'check_br_cnpj(x)', 'verify_br_cnpj(x)', 'validate_brazilian_cnpj(x)', 'validate_cnpj(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.br.cnpj import validate\nvalidate = other\nvalidate(x)', 'from stdnum.br import cnpj as c\nc = other\nc.validate(x)', 'import stdnum.br.cpf\nstdnum.br.cpf.validate(x)', 'import stdnum.bg.vat as v\nv.validate(x)', 'from stdnum.br.cpf import validate as validate_cnpj\nvalidate_cnpj(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Brazilian CNPJ.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.br.cnpj import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'br_cnpj_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-br-cnpj-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Brazilian CNPJ.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.br.cnpj import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-br-cnpj-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'br_cnpj_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'br_cnpj_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))

@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.br import cnpj as m
        for name in ('validate', 'is_valid', 'compact', 'format', 'calc_check_digits'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('checksum', 'info', 'split', 'mask', 'calc_check_digit'):
            self.assertFalse(hasattr(m, name))

    def test_valid_and_compact(self):
        from stdnum.br import cnpj as m
        for value in ('11.222.333/0001-81', '11222333000181', ' 11 222 333 0001 81 ', '11-222-333-0001-81', '１１２２２３３３０００１８１'):
            self.assertEqual(m.validate(value), '11222333000181')
            self.assertTrue(m.is_valid(value))
        for value, expected in (('04.252.011/0001-10', '04252011000110'), ('16.727.230/0001-97', '16727230000197'), ('12. ABC.345 /01DE–35', '12ABC34501DE35'), ('12abc34501de35', '12ABC34501DE35'), ('00000000000191', '00000000000191')):
            self.assertEqual(m.validate(value), expected)
        for value, expected in (('abcdefghijklmn', 'ABCDEFGHIJKLMN'), ('', ''), ('a=b_c\\d', 'A=B_C\\D')):
            self.assertEqual(m.compact(value), expected)
        for value, expected in (('11222333000181', '11.222.333/0001-81'), ('12ABC34501DE35', '12.ABC.345/01DE-35'), ('', '../-'), ('abc', 'AB.C./-')):
            self.assertEqual(m.format(value), expected)
        for value, expected in (('112223330001', '81'), ('042520110001', '10'), ('12ABC34501DE', '35'), ('000000000000', '00'), ('', '00')):
            self.assertEqual(m.calc_check_digits(value), expected)

    def test_errors(self):
        from stdnum.br import cnpj as m
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for exc, values in ((InvalidChecksum, ('11222333000182', '11111111111111', 'abcdefghijklmn', '1122233300018A')), (InvalidFormat, ('00000000000000', '', '=', '16.727.230/0001=97', '11_222_333_0001_81')), (InvalidLength, ('1122233300018', '112223330001811'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
