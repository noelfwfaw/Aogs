"""Offline unit tests for Brown Dust II coupon redemption (BrowndustRedeem)."""

import datetime as dt
import unittest
from unittest.mock import Mock, patch

from module.config import server
from module.coupon.codes import EXPIRED, FAILED, INVALID, REDEEMED, USED

_IMPORT_SERVER = server.server
try:
    server.set_server('browndust')
    from module.browndust.redeem import BrowndustRedeem, classify_result  # noqa: E402
finally:
    server.set_server(_IMPORT_SERVER)


class BrowndustRedeemTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('browndust')

    def test_classify_result_outcomes_and_transient_network_errors(self):
        self.assertEqual(classify_result('序列号输入完毕请登录游戏确认奖励'), REDEEMED)
        self.assertEqual(classify_result('本序列号已使用完毕'), USED)
        self.assertEqual(classify_result('无效的序列号请重新确认'), INVALID)
        self.assertEqual(classify_result('该序列号已过期'), EXPIRED)
        self.assertEqual(classify_result(''), FAILED)
        self.assertEqual(classify_result('未知提示文字'), FAILED)

        # Real garbled OCR from L:\log\2026-12-31_失落.txt (14:37:02)
        self.assertIsNone(classify_result('出现首时性指终状大目不稳定请检查目前的网络伙态是否想定'))
        self.assertIsNone(classify_result('暂时性错误请稍后'))
        self.assertIsNone(classify_result('请求超时'))

    def test_coupon_redeem_retries_on_transient_network_error(self):
        task = BrowndustRedeem.__new__(BrowndustRedeem)
        task.device = Mock()
        task.wait_until_still = Mock(return_value=True)
        task.coupon_page_ready = Mock(return_value=True)
        task.coupon_locate = Mock(return_value=(641, 595))
        task.coupon_tap = Mock()
        task.coupon_clear = Mock()
        task.coupon_input_wait = Mock(return_value=True)
        task.coupon_answer = Mock(return_value='出现首时性指终状大目不稳定请检查目前的网络伙态是否想定')

        code = {
            'code': 'BD2RADIOWOLF',
            'content': 'test',
            'end_at': dt.datetime(2026, 12, 31, tzinfo=dt.timezone.utc),
        }
        status = task.coupon_redeem(code)
        self.assertIsNone(status)

        # Ensure run() skips book.mark() when coupon_redeem returns None.
        task.config = Mock()
        task.coupon_fetch = Mock(return_value=[code])
        task.coupon_open = Mock(return_value=True)
        task.coupon_exit = Mock()
        task.coupon_redeem = Mock(return_value=None)
        book = Mock()
        book.pending.return_value = [code]
        with patch('module.browndust.redeem.CodeBook', return_value=book), \
             patch('module.browndust.redeem.clear_record_if_requested'):
            task.run()
        book.mark.assert_not_called()
        task.config.task_delay.assert_called_once_with(server_update=True)


if __name__ == '__main__':
    unittest.main()
