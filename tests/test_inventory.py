from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, ExitStack
from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

from backend import inventory, main


class InventoryTest(unittest.TestCase):
    today = date(2027, 1, 10)
    ginger = "Gừng hạt chia"
    pandan = "Lá dứa"

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = stack.enter_context(TemporaryDirectory())
        stack.enter_context(patch.object(main, 'DB', Path(directory) / 'products.db'))
        stack.enter_context(patch.object(main, 'sessions', {}))
        self.clock = stack.enter_context(patch.object(inventory, 'vn_today', return_value=self.today))
        main.init_db()

    def add_lot(self, code, qty, cost, days=30, product='nest50', flavor=''):
        lot = inventory.NewLot(
            product_id=product, flavor=flavor, code=code, quantity=qty, unit_cost=cost,
            expires_on=(self.today + timedelta(days=days)).isoformat(),
        )
        return main.create_lot(lot)['id']

    def stock(self, product='nest50'):
        return next(p['available_by_flavor'] for p in main.get_products() if p['id'] == product)

    def lots(self):
        return {lot['code']: lot for lot in main.list_inventory()['lots']}

    def order_input(self, *items):
        return main.OrderInput(
            request_id=uuid4().hex, customer='Khách kiểm thử', phone='0900000000',
            items=[{'id': product, 'flavor': flavor, 'qty': qty} for product, flavor, qty in items],
        )

    def place(self, *items):
        return main.create_order(self.order_input(*items), BackgroundTasks())

    def change_status(self, order, status):
        return main.update_order(order['id'], {'status': status})

    def test_nearest_expiry_first_cost_and_idempotent_cancellation(self):
        self.add_lot('later', 5, 20_000, 30, 'stew50', self.ginger)
        self.add_lot('today', 2, 12_000, 0, 'stew50', self.ginger)
        self.add_lot('pandan', 3, 40_000, 10, 'stew50', self.pandan)
        self.add_lot('expired', 9, 500, -1, 'stew50', self.ginger)
        data = self.order_input(('stew50', self.ginger, 4))
        tasks = BackgroundTasks()
        order = main.create_order(data, tasks)
        self.assertEqual(main.create_order(data, tasks), order)
        self.assertEqual(len(tasks.tasks), 1)
        self.assertNotIn('cost', order)
        self.assertNotIn('lots', order)
        remaining = self.stock('stew50')
        self.assertEqual((remaining[self.ginger], remaining[self.pandan]), (3, 3))

        allocated = main.list_orders()[0]
        self.assertEqual([(lot['code'], lot['quantity']) for lot in allocated['lots']], [('today', 2), ('later', 2)])
        self.assertEqual(allocated['cost'], 64_000)
        self.assertEqual(allocated['gross_profit'], 136_000)

        lot = self.lots()['later']
        main.update_lot(lot['id'], inventory.LotUpdate(**{**lot, 'unit_cost': 99_000}))
        self.change_status(order, 'completed')
        self.assertEqual(main.list_orders()[0]['cost'], 64_000)
        self.assertEqual(self.stock('stew50'), remaining)
        self.change_status(order, 'cancelled')
        self.change_status(order, 'cancelled')
        lots = self.lots()
        self.assertEqual([lots[k]['quantity'] for k in ('today','later','expired','pandan')], [2,5,9,3])

    def test_shortage_rolls_back_whole_order_and_duplicate_lines_cannot_oversell(self):
        self.add_lot('50', 4, 10)
        self.add_lot('100', 1, 20, product='nest100')
        for items in [
            (('nest50', '', 2), ('nest50', '', 3)),
            (('nest50', '', 2), ('nest100', '', 2)),
        ]:
            with self.assertRaises(HTTPException) as error:
                self.place(*items)
            self.assertEqual(error.exception.status_code, 409)
            self.assertEqual(self.stock(), {'': 4})
            self.assertEqual(self.stock('nest100'), {'': 1})
            self.assertFalse(main.list_orders())

    def test_concurrent_orders_cannot_oversell(self):
        self.add_lot('single', 1, 10)
        barrier = Barrier(2, timeout=5)

        def submit():
            data = self.order_input(('nest50', '', 1))
            barrier.wait()
            try:
                main.create_order(data, BackgroundTasks())
                return 200
            except HTTPException as error:
                return error.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = [pool.submit(submit) for _ in range(2)]
            self.assertCountEqual([first.result(), second.result()], [200, 409])
        self.assertEqual(self.stock(), {'': 0})
        self.assertEqual(len(main.list_orders()), 1)

    def test_concurrent_retries_and_cancels_change_stock_once(self):
        self.add_lot('two', 2, 100)
        data = self.order_input(('nest50', '', 1))
        barrier = Barrier(2, timeout=5)

        def submit():
            barrier.wait()
            return main.create_order(data, BackgroundTasks())

        def cancel(order):
            barrier.wait()
            return self.change_status(order, 'cancelled')

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = [pool.submit(submit) for _ in range(2)]
            order = first.result()
            self.assertEqual(order, second.result())
            self.assertEqual(self.stock(), {'': 1})
            cancellations = [pool.submit(cancel, order) for _ in range(2)]
            for future in cancellations:
                self.assertTrue(future.result()['ok'])
        self.assertEqual(self.stock(), {'': 2})

    def test_reopen_uses_current_stock_and_restores_expired_lot_for_inspection(self):
        self.add_lot('expires', 1, 10, days=0)
        order = self.place(('nest50', '', 1))
        self.clock.return_value = self.today + timedelta(days=1)
        self.change_status(order, 'cancelled')
        self.assertEqual(self.lots()['expires']['quantity'], 1)
        self.assertEqual(self.stock(), {'': 0})
        with self.assertRaises(HTTPException) as error:
            self.change_status(order, 'confirmed')
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(main.list_orders()[0]['status'], 'cancelled')
        self.assertEqual(main.list_orders()[0]['lots'][0]['code'], 'expires')

        self.add_lot('newer', 1, 25)
        self.change_status(order, 'confirmed')
        self.assertEqual(self.stock(), {'': 0})
        self.assertEqual(main.list_orders()[0]['cost'], 25)
        self.change_status(order, 'cancelled')
        self.assertEqual(self.lots()['newer']['quantity'], 1)
        self.assertEqual(self.lots()['expires']['quantity'], 1)

    def test_removed_flavors_and_products_keep_lots_and_can_receive_returns(self):
        self.add_lot('old flavor', 2, 10, product='stew50', flavor=self.ginger)
        order = self.place(('stew50', self.ginger, 1))
        main.save_product('stew50', 'Yến chưng', '50gr', '50000', '', '', '', self.pandan, None, is_update=True)
        self.assertEqual(self.stock('stew50'), {self.pandan: 0})
        self.assertFalse(self.lots()['old flavor']['listed'])
        main.delete('stew50')
        self.change_status(order, 'cancelled')
        self.assertEqual(self.lots()['old flavor']['quantity'], 2)
        with self.assertRaises(HTTPException):
            self.change_status(order, 'new')
        self.assertEqual(main.list_orders()[0]['status'], 'cancelled')

    def test_lot_validation_and_stale_edits(self):
        self.add_lot('L01', 4, 0)
        old = self.lots()['L01']
        with self.assertRaises(HTTPException) as duplicate:
            self.add_lot(' L01 ', 3, 15)
        self.assertEqual(duplicate.exception.status_code, 409)
        with self.assertRaises(HTTPException) as invalid_date:
            main.update_lot(old['id'], inventory.LotUpdate(**{**old, 'expires_on': '2027-02-30'}))
        self.assertEqual(invalid_date.exception.status_code, 400)
        with self.assertRaises(ValidationError):
            inventory.LotUpdate(**{**old, 'quantity': -1})
        with self.assertRaises(ValidationError):
            inventory.LotUpdate(**{**old, 'unit_cost': True})
        self.place(('nest50', '', 1))
        with self.assertRaises(HTTPException) as stale:
            main.update_lot(old['id'], inventory.LotUpdate(**old))
        self.assertEqual(stale.exception.status_code, 409)
        current = self.lots()['L01']
        main.update_lot(current['id'], inventory.LotUpdate(**{**current, 'quantity': 0}))
        self.assertEqual(self.stock(), {'': 0})
        self.assertEqual(main.list_orders()[0]['cost'], 0)

    def test_expiry_cutoff_and_manual_sales_toggle(self):
        for code, days in [('expired', -1), ('today', 0), ('last_warning', 7), ('later', 8)]:
            self.add_lot(code, 1, 500, days)
        self.assertEqual(self.stock(), {'': 3})
        self.assertEqual({code: lot['status'] for code, lot in self.lots().items()}, {
            'expired': 'expired', 'today': 'expiring', 'last_warning': 'expiring', 'later': 'usable',
        })
        main.set_stock('nest50', {'in_stock': False})
        self.assertEqual(self.stock(), {'': 0})
        kept = next(p for p in main.list_inventory()['products'] if p['id'] == 'nest50')
        self.assertEqual(kept['variants'], [{'flavor': '', 'available': 3}])
        self.assertFalse(kept['selling_enabled'])
        with self.assertRaises(HTTPException):
            self.place(('nest50', '', 1))
        main.set_stock('nest50', {'in_stock': True})
        self.assertEqual(self.stock(), {'': 3})

    def test_empty_existing_catalog_stays_empty_on_restart(self):
        for product in main.get_products():
            main.delete(product['id'])
        main.init_db()
        self.assertEqual(main.get_products(), [])


class MigrationTest(unittest.TestCase):
    def test_v25_rows_preserved_and_legacy_order_never_changes_stock(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / 'legacy.db'
            with closing(sqlite3.connect(db)) as c, c:
                c.execute("""CREATE TABLE products(id TEXT PRIMARY KEY,name TEXT NOT NULL,weight TEXT NOT NULL,
                          price INTEGER NOT NULL,tag TEXT DEFAULT '',image TEXT DEFAULT '',emoji TEXT DEFAULT '',
                          flavors TEXT DEFAULT '[]',category TEXT DEFAULT '',updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                          in_stock INTEGER NOT NULL DEFAULT 1 CHECK(in_stock IN (0,1)))""")
                c.execute("INSERT INTO products(id,name,weight,price,flavors,image,in_stock) VALUES(?,?,?,?,?,?,?)",
                          ('legacy', 'Hũ yến', '50gr', 50_000, '["Gừng"]', '/images/legacy.jpg', 0))
                c.execute("CREATE TABLE admin_credentials(id INTEGER PRIMARY KEY CHECK(id=1),salt TEXT NOT NULL,hash TEXT NOT NULL)")
                salt = bytes.fromhex('11' * 16)
                c.execute("INSERT INTO admin_credentials VALUES(1,?,?)", (salt.hex(), main.pin_hash('legacy-pin', salt)))
                c.execute('CREATE TABLE orders(id TEXT PRIMARY KEY, request_id TEXT UNIQUE, created TEXT, status TEXT, payload TEXT, telegram TEXT)')
                payload = {'total': 50_000, 'message': 'V2.5', 'items': [{'name': 'Hũ yến', 'flavor': 'Gừng', 'qty': 1}]}
                c.execute("INSERT INTO orders VALUES(?,?,?,?,?,?)", ('TN-LEGACY','request-legacy-0123',
                          '2026-01-01T00:00:00+00:00','completed',json.dumps(payload),json.dumps({'state':'sent'})))
            tables = ('products', 'orders', 'admin_credentials')

            def snapshot():
                with closing(sqlite3.connect(db)) as c:
                    return [c.execute('SELECT * FROM ' + table).fetchall() for table in tables]

            before = snapshot()
            with patch.object(main, 'DB', db), patch.object(main, 'sessions', {}):
                main.init_db()
                main.init_db()
                self.assertEqual(before, snapshot())
                self.assertTrue(main.login({'pin': 'legacy-pin'})['token'])
                old, = main.list_orders()
                self.assertEqual(old['total'], 50_000)
                self.assertEqual(old['telegram'], 'sent')
                self.assertIsNone(old['cost'])
                self.assertIsNone(old['gross_profit'])
                self.assertFalse(main.get_products()[0]['selling_enabled'])
                self.assertEqual(main.get_products()[0]['available_by_flavor'], {'Gừng': 0})

                main.set_stock('legacy', {'in_stock': True})
                main.create_lot(inventory.NewLot(product_id='legacy', flavor='Gừng', code='opening',
                    quantity=2, unit_cost=20_000, expires_on=(inventory.vn_today() + timedelta(days=30)).isoformat()))
                for new_status in ('cancelled', 'confirmed', 'completed'):
                    main.update_order(old['id'], {'status': new_status})
                    self.assertEqual(main.get_products()[0]['available_by_flavor'], {'Gừng': 2})
                    self.assertIsNone(main.list_orders()[0]['cost'])


if __name__ == '__main__':
    unittest.main()
