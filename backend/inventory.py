from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import sqlite3

from fastapi import HTTPException
from pydantic import BaseModel, Field


VN_TIME = timezone(timedelta(hours=7))
LOW_STOCK = 5
EXPIRING_DAYS = 7
MAX_QUANTITY = 1_000_000
MAX_UNIT_COST = 1_000_000_000


def vn_today():
    return datetime.now(VN_TIME).date()


def init_inventory(conn):
    # Product IDs and flavor names stay on lots after a catalog edit or deletion.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS inventory_lots (
            id INTEGER PRIMARY KEY,
            product_id TEXT NOT NULL,
            product_label TEXT NOT NULL,
            flavor TEXT NOT NULL,
            code TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity >= 0),
            unit_cost INTEGER NOT NULL CHECK (unit_cost >= 0),
            version INTEGER NOT NULL DEFAULT 0,
            UNIQUE (product_id, flavor, code)
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS inventory_by_expiry
        ON inventory_lots (product_id, flavor, expires_on, id)
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_lots (
            order_id TEXT NOT NULL REFERENCES orders(id),
            lot_id INTEGER NOT NULL REFERENCES inventory_lots(id),
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            unit_cost INTEGER NOT NULL CHECK (unit_cost >= 0),
            PRIMARY KEY (order_id, lot_id)
        )
    """)


def flavors(product):
    return list(dict.fromkeys(product['flavors'])) or ['']


def variant_label(product, flavor=''):
    label = f"{product['name']} ({product['weight']})"
    return f'{label} · {flavor}' if flavor else label


def available_stock(conn, today):
    return {
        (row['product_id'], row['flavor']): row['available']
        for row in conn.execute("""
            SELECT product_id, flavor, SUM(quantity) AS available
            FROM inventory_lots WHERE expires_on >= ? AND quantity > 0
            GROUP BY product_id, flavor
        """, (today,))
    }


def reserve_stock(conn, order_id, required, catalog):
    today = vn_today().isoformat()
    for (product_id, flavor), needed in required.items():
        product = catalog.get(product_id)
        if not product or flavor not in flavors(product):
            raise HTTPException(409, 'Sản phẩm hoặc hương vị không còn bán.')
        label = variant_label(product, flavor)
        if not product['in_stock']:
            raise HTTPException(409, f'{label} đang tạm ngừng bán.')

        lots = conn.execute("""
            SELECT id, quantity, unit_cost
            FROM inventory_lots
            WHERE product_id = ? AND flavor = ? AND expires_on >= ? AND quantity > 0
            ORDER BY expires_on, id
        """, (product_id, flavor, today)).fetchall()
        available = sum(lot['quantity'] for lot in lots)
        if available < needed:
            raise HTTPException(409, f'{label} còn {available} sản phẩm có thể đặt. Vui lòng kiểm tra số lượng.')

        for lot in lots:
            taken = min(lot['quantity'], needed)
            conn.execute("""
                UPDATE inventory_lots SET quantity = quantity - ?, version = version + 1 WHERE id = ?
            """, (taken, lot['id']))
            conn.execute("""
                INSERT INTO order_lots (order_id, lot_id, quantity, unit_cost) VALUES (?, ?, ?, ?)
            """, (order_id, lot['id'], taken, lot['unit_cost']))
            needed -= taken
            if not needed:
                break


def restore_stock(conn, order_id):
    conn.execute("""
        UPDATE inventory_lots
        SET quantity = quantity + (SELECT quantity FROM order_lots WHERE order_id = ? AND lot_id = inventory_lots.id),
            version = version + 1
        WHERE id IN (SELECT lot_id FROM order_lots WHERE order_id = ?)
    """, (order_id, order_id))


def reopen_stock(conn, order_id, catalog):
    required = Counter()
    for row in conn.execute("""
        SELECT l.product_id, l.flavor, a.quantity
        FROM order_lots a JOIN inventory_lots l ON l.id = a.lot_id
        WHERE a.order_id = ?
    """, (order_id,)):
        required[row['product_id'], row['flavor']] += row['quantity']
    if required:
        conn.execute('DELETE FROM order_lots WHERE order_id = ?', (order_id,))
        reserve_stock(conn, order_id, required, catalog)


def order_lots(conn):
    by_order = defaultdict(list)
    for row in conn.execute("""
        SELECT a.order_id, a.quantity, a.unit_cost, l.code, l.expires_on, l.product_label, l.flavor
        FROM order_lots a JOIN inventory_lots l ON l.id = a.lot_id
        ORDER BY l.expires_on, l.id
    """):
        lot = dict(row)
        by_order[lot.pop('order_id')].append(lot)
    return by_order


def inventory_overview(conn, products):
    now = vn_today()
    today = now.isoformat()
    cutoff = (now + timedelta(days=EXPIRING_DAYS)).isoformat()
    available = available_stock(conn, today)
    variants = {
        (p['id'], flavor): variant_label(p)
        for p in products
        for flavor in flavors(p)
    }
    lots = []
    for row in conn.execute('SELECT * FROM inventory_lots ORDER BY expires_on, id'):
        lot = dict(row)
        key = lot['product_id'], lot['flavor']
        lot['listed'] = key in variants
        lot['product_label'] = variants.get(key, lot['product_label'])
        expiry = lot['expires_on']
        if expiry < today:
            lot['status'] = 'expired'
        elif expiry <= cutoff:
            lot['status'] = 'expiring'
        else:
            lot['status'] = 'usable'
        lots.append(lot)
    return {
        'today': today,
        'low_stock_threshold': LOW_STOCK,
        'expiring_days': EXPIRING_DAYS,
        'products': [{
            'id': p['id'],
            'name': p['name'],
            'weight': p['weight'],
            'selling_enabled': bool(p['in_stock']),
            'variants': [{'flavor': f, 'available': available.get((p['id'], f), 0)} for f in flavors(p)],
        } for p in products],
        'lots': lots,
    }


class LotDetails(BaseModel):
    code: str = Field(min_length=1, max_length=80)
    expires_on: str = Field(min_length=10, max_length=10)
    quantity: int = Field(strict=True, ge=0, le=MAX_QUANTITY)
    unit_cost: int = Field(strict=True, ge=0, le=MAX_UNIT_COST)

    def validated_fields(self):
        code = self.code.strip()
        if not code:
            raise HTTPException(400, 'Vui lòng nhập mã lô.')
        try:
            expiry = date.fromisoformat(self.expires_on).isoformat()
        except ValueError:
            raise HTTPException(400, 'Hạn sử dụng không hợp lệ.')
        if expiry != self.expires_on:
            raise HTTPException(400, 'Hạn sử dụng phải theo định dạng YYYY-MM-DD.')
        return code, expiry, self.quantity, self.unit_cost


class NewLot(LotDetails):
    product_id: str
    flavor: str = ''
    quantity: int = Field(strict=True, ge=1, le=MAX_QUANTITY)


class LotUpdate(LotDetails):
    version: int = Field(strict=True, ge=0)


def add_lot(conn, data, product):
    fields = data.validated_fields()
    if not product or data.flavor not in flavors(product):
        raise HTTPException(404, 'Không tìm thấy sản phẩm hoặc hương vị.')
    inserted = conn.execute("""
        INSERT INTO inventory_lots (product_id, product_label, flavor, code, expires_on, quantity, unit_cost)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (product_id, flavor, code) DO NOTHING
    """, (data.product_id, variant_label(product), data.flavor, *fields))
    if not inserted.rowcount:
        raise HTTPException(409, 'Mã lô đã tồn tại cho sản phẩm và hương vị này.')
    return inserted.lastrowid


def edit_lot(conn, lot_id, data):
    fields = data.validated_fields()
    lot = conn.execute('SELECT version FROM inventory_lots WHERE id = ?', (lot_id,)).fetchone()
    if not lot:
        raise HTTPException(404, 'Không tìm thấy lô hàng.')
    if lot['version'] != data.version:
        raise HTTPException(409, 'Lô đã thay đổi. Vui lòng mở lại lô để kiểm tra số lượng mới nhất.')
    try:
        conn.execute("""
            UPDATE inventory_lots
            SET code = ?, expires_on = ?, quantity = ?, unit_cost = ?, version = version + 1
            WHERE id = ?
        """, (*fields, lot_id))
    except sqlite3.IntegrityError:
        raise HTTPException(409, 'Mã lô đã tồn tại cho sản phẩm và hương vị này.')
