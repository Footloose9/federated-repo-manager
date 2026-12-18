"""Tests for Treasury faculty."""
import unittest
from Core.events import Event, EventKind, EventBus
from Faculties.treasury import Treasury, LedgerEntry, AccountState, create_treasury


class TestTreasury(unittest.TestCase):
    """Treasury contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.treasury = create_treasury(self.bus)

    def test_credit(self):
        entry = self.treasury.credit("account1", 100, "ref1")
        self.assertEqual(entry.account, "account1")
        self.assertEqual(entry.amount, 100)
        self.assertEqual(entry.kind, "credit")
        self.assertEqual(entry.reference, "ref1")

        self.assertEqual(self.treasury.balance("account1"), 100)

    def test_debit(self):
        self.treasury.credit("account1", 100, "ref1")
        entry = self.treasury.debit("account1", 30, "ref2")
        self.assertEqual(entry.amount, -30)
        self.assertEqual(entry.kind, "debit")

        self.assertEqual(self.treasury.balance("account1"), 70)

    def test_transfer(self):
        self.treasury.credit("account1", 100, "ref1")
        debit, credit = self.treasury.transfer("account1", "account2", 40, "ref2")

        self.assertEqual(debit.amount, -40)
        self.assertEqual(credit.amount, 40)
        self.assertEqual(self.treasury.balance("account1"), 60)
        self.assertEqual(self.treasury.balance("account2"), 40)

    def test_state(self):
        self.treasury.credit("account1", 100, "ref1")
        self.treasury.debit("account1", 30, "ref2")

        state = self.treasury.state("account1")
        self.assertEqual(state.account, "account1")
        self.assertEqual(state.balance, 70)
        self.assertEqual(len(state.entries), 2)

    def test_all_accounts(self):
        self.treasury.credit("account1", 100, "ref1")
        self.treasury.credit("account2", 50, "ref2")
        self.treasury.debit("account1", 20, "ref3")

        balances = self.treasury.all_accounts()
        self.assertEqual(balances["account1"], 80)
        self.assertEqual(balances["account2"], 50)

    def test_negative_balance_allowed(self):
        # Treasury doesn't enforce balance constraints — just accounts
        self.treasury.debit("account1", 50, "ref1")
        self.assertEqual(self.treasury.balance("account1"), -50)


if __name__ == "__main__":
    unittest.main()
