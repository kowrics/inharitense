"""Inventory location allocations are authoritative for on-hand units.
All changes run in the caller's transaction, including aggregate stock and history.
"""
from datetime import datetime
from sqlalchemy import select
from .models import Inventory, InventoryLocation, LocationMovement
from .database import model_row

UNKNOWN='Unspecified'
MULTIPLE='Multiple Locations'

def canonical(value):
    name=' '.join(str(value or '').split()) or UNKNOWN
    if len(name)>120 or name.casefold()==MULTIPLE.casefold():
        raise ValueError('Enter a physical location, not Multiple Locations (maximum 120 characters).')
    return name, name.casefold()

def allocations(c,iid):
    return list(c.session.scalars(select(InventoryLocation).where(InventoryLocation.inventory_id==iid).order_by(InventoryLocation.location_key)))

def breakdown(c,iid):
    return [{'location':r.location,'quantity':r.quantity} for r in allocations(c,iid)]

def lock_item(c,iid):
    item=c.session.scalar(select(Inventory).where(Inventory.id==iid,Inventory.deleted_at.is_(None)).with_for_update().execution_options(populate_existing=True))
    if not item: raise ValueError('Inventory item not found.')
    return item

def validate(c,item):
    rows=allocations(c,item.id)
    if sum(r.quantity for r in rows)!=item.qty:
        raise ValueError('Location quantities do not match stock. Contact an administrator before changing this item.')
    return rows

def record(c,item,quantity,source,dest,kind,note,user_id,transfer_id=None):
    c.session.add(LocationMovement(inventory_id=item.id,quantity=quantity,source=source,destination=dest,kind=kind,note=note,user_id=user_id,transfer_id=transfer_id,created_at=datetime.now()))

def add(c,item,location,quantity):
    name,key=canonical(location)
    row=next((r for r in allocations(c,item.id) if r.location_key==key),None)
    if row: row.quantity+=quantity;name=row.location
    else: c.session.add(InventoryLocation(inventory_id=item.id,location=name,location_key=key,quantity=quantity))
    c.session.flush()
    return name

def remove(c,rows,location,quantity):
    _,key=canonical(location)
    row=next((r for r in rows if r.location_key==key),None)
    if not row or row.quantity<quantity: raise ValueError(f'Only {row.quantity if row else 0} units are available at {location or UNKNOWN}.')
    name=row.location
    if row.quantity==quantity: c.session.delete(row)
    else: row.quantity-=quantity
    c.session.flush()
    return name

def sync(c,item):
    rows=validate(c,item)
    if len(rows)>1: item.location=MULTIPLE
    elif rows: item.location=rows[0].location
    elif item.location==MULTIPLE: item.location=UNKNOWN
    item.updated_at=datetime.now()
    c.session.flush()

def stock_delta(c,item,delta,location,note,user_id):
    rows=validate(c,item)
    if item.qty+delta<0: raise ValueError(f'Only {item.qty} {item.unit} available.')
    if not delta:return
    if not location:
        if len(rows)>1: raise ValueError('Select a specific location for this stock movement.')
        location=rows[0].location if rows else item.location or UNKNOWN
    if delta>0:
        name=add(c,item,location,delta)
        record(c,item,delta,None,name,'Stock IN',note,user_id)
    else:
        name=remove(c,rows,location,-delta)
        record(c,item,-delta,name,None,'Stock OUT',note,user_id)
        item.times_out=(item.times_out or 0)-delta
    item.qty+=delta
    sync(c,item)

def validate_transfer(c,item,source,dest,quantity):
    rows=validate(c,item)
    _,sk=canonical(source);_,dk=canonical(dest)
    if sk==dk:raise ValueError('Choose two different locations.')
    row=next((r for r in rows if r.location_key==sk),None)
    if not row or row.quantity<quantity:raise ValueError(f'Only {row.quantity if row else 0} units are available at {source}.')
    return rows

def transfer(c,item,source,dest,quantity,note,user_id,transfer_id=None,kind='Transfer'):
    rows=validate_transfer(c,item,source,dest,quantity)
    source=remove(c,rows,source,quantity)
    dest=add(c,item,dest,quantity)
    record(c,item,quantity,source,dest,kind,note,user_id,transfer_id)
    sync(c,item)

def edit_location(c,item,location,user_id):
    rows=validate(c,item)
    if location==item.location:return
    name,key=canonical(location)
    if len(rows)>1:raise ValueError('Use Asset Circulation to move stock between individual locations.')
    if rows and rows[0].location_key!=key:
        transfer(c,item,rows[0].location,name,rows[0].quantity,'Inventory location edit',user_id,kind='Location edit')
    elif not rows: item.location=name;sync(c,item)

def seed(c,item,location,kind='Opening balance'):
    if item.qty:
        name=add(c,item,location,item.qty)
        record(c,item,item.qty,None,name,kind,'Existing on-hand balance; no historical location inferred.',None)
    sync(c,item)
