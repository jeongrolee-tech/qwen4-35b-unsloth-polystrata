"""CPU regression for packed Qwen4 LoRA export."""
import unittest

import numpy as np

from export_only import fuse_qkv_gate


class PackedLoRATest(unittest.TestCase):
    def test_fused_delta_preserves_both_projections(self):
        rng = np.random.default_rng(3407)
        alpha = 16
        qkv = (rng.normal(size=(16, 5)), rng.normal(size=(8, 16)))
        gate = (rng.normal(size=(16, 5)), rng.normal(size=(4, 16)))
        a, b = fuse_qkv_gate(qkv, gate)
        self.assertEqual(a.shape, (32, 5))
        self.assertEqual(b.shape, (12, 32))
        expected = np.vstack([(alpha / len(x)) * (y @ x) for x, y in (qkv, gate)])
        np.testing.assert_allclose((alpha / len(a)) * (b @ a), expected, atol=1e-12)
