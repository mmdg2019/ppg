from odoo import api, fields, models, _
from odoo.tools import OrderedSet
from collections import defaultdict
from odoo.exceptions import ValidationError
import pytz
from datetime import date, datetime, time
from dateutil.relativedelta import relativedelta



class SaleOrder(models.Model):
    _inherit = 'sale.order'
    
    lock_warn_msg = fields.Text(
                "Sale Lock Warning",
                help="Internal warning for the partner as set by the user.")
    qty_lock_warn_msg = fields.Text(
                "Sale Qty Lock Warning",
                help="Internal warning for the partner or the products as set by the user.")
    
    def get_month_with_sales_amount(self, partner_id, company_id, date_to, date_from):
       # find monthly sales over given date range
        groups = self.env['sale.order']._read_group(
                    domain=[
                        ('partner_id', '=', partner_id),
                        ('company_id', '=', company_id),
                        ('state', 'in', ['sale']),
                        ('date_order', '>=', fields.Datetime.to_datetime(date_from)),
                        ('date_order', '<=', fields.Datetime.to_datetime(date_to)),
                    ],
                    groupby=['date_order:month', 'currency_id'],
                    aggregates=['amount_total:sum'],)
        # Find the month with the largest sales amount
        if groups:
            largest_group = max(groups, key=lambda g: g[2])

            largest_month = largest_group[0]
            currency = largest_group[1]
            largest_amount = largest_group[2]
        else:
            largest_month = False
            currency = False
            largest_amount = 0.0

        return largest_month, currency, largest_amount  

    def get_month_with_qty(self, product_ids, partner_id, company_id, date_to, date_from):
        # get monthly sales qty of given products over given date range
        groups = self.env['sale.order.line']._read_group(
                        domain=[
                            ('order_id.partner_id', '=', partner_id),
                            ('order_id.company_id', '=', company_id),
                            ('order_id.state', 'in', ['sale']),
                            ('order_id.date_order', '>=', date_from),
                            ('order_id.date_order', '<=', date_to),
                            ('product_id', 'in', product_ids),
                            ('display_type', '=', False),
                        ],
                        groupby=[
                            'product_id',
                            'order_id.date_order:month',
                            'product_uom_id',
                        ], aggregates=['product_uom_qty:sum'],)

        # Find the largest monthly quantity for each product
        largest_qty = {}
        if groups:
            # Accumulate converted quantities by product and month
            monthly_qty = {}
            product_uoms = {}

            for product, month, uom, qty in groups:
                product_id = product.id
                product_uoms[product_id] = product.uom_id
                month_key = month
                product_name = product.name

                # Convert to product's default UoM
                converted_qty = uom._compute_quantity(
                    qty,
                    product.uom_id,
                    round=False,)

                key = (product_id, month_key)

                monthly_qty[key] = (monthly_qty.get(key, 0.0) + converted_qty)

            # Find the largest monthly quantity for each product
            largest_qty = {}

            for (product_id, month), qty in monthly_qty.items():
                if (product_id not in largest_qty or qty > largest_qty[product_id]['qty']):

                    largest_qty[product_id] = {
                        'month': month,
                        'qty': qty,
                        'uom': product_uoms[product_id],
                        'product_name': product_name,}
        return largest_qty

    def check_product_sale_qty_confirm(self, partner_id, company_id, date_to, date_from, today, current_month, order_line):
        
        product_ids = [line['product_id'].id for line in self.order_line]
        partner = self.env['res.partner'].browse(partner_id)
        # largest sale qty, and month for previous 12 months excluding current month (confirmed SO)
        l_qty = self.get_month_with_qty(product_ids, partner_id=partner_id, company_id=company_id, date_to=date_to, date_from=date_from)
        # sale qty for current month (confirmed SO) excluding current SO
        cmonth_qty = self.get_month_with_qty(product_ids, partner_id=partner_id, company_id=company_id, date_to=today, date_from=current_month)
        warning = 0                            
        warning_msg = OrderedSet()
        if l_qty: 
            # cmonth_confirmed_qty: sale qty for current month (confirmed SO)
            # cmonth_qty:  sale qty for current month including current SO
            if cmonth_qty:        
                cmonth_confirmed_qty = cmonth_qty.copy() 
            else:
                cmonth_qty = {}
                cmonth_confirmed_qty = {}
            product_qty = defaultdict(float)

            for line in order_line:               

                    product_id = line['product_id'].id
                    qty = line['product_uom_qty']
                    uom_id = line['product_uom_id'].id

                    if product_id:
                        product = self.env['product.product'].browse(product_id)
                        uom = self.env['uom.uom'].browse(uom_id)

                        qty = uom._compute_quantity(qty, product.uom_id)
                        product_qty[product_id] += qty

            order_lines = [{
                    'product_id': product_id,
                    'product_uom_qty': qty,
                    'product_uom_id': self.env['product.product'].browse(product_id).uom_id,
                    'product_name': self.env['product.product'].browse(product_id).name,
                }
                for product_id, qty in product_qty.items()]        
            
            for product_id in product_ids:
                if product_id in cmonth_qty.keys(): 
                    cmonth_qty[product_id]['qty'] += [line['product_uom_qty'] for line in order_lines if line['product_id'] == product_id][0]
                else:
                    cmonth_qty[product_id] = {  'month': fields.Datetime.to_datetime(current_month),
                                                'qty': [line['product_uom_qty'] for line in order_lines if line['product_id'] == product_id][0],
                                                'uom': self.env['product.product'].browse(product_id).uom_id,
                                                'product_name': self.env['product.product'].browse(product_id).name,}         
                        
            block = 0
            block_msg = OrderedSet()
            block_msg.add('The SO can not be saved.' + '\n' + 'Customer: ' + partner.name + '\n' + 'Quantity Locked')
            warning_msg.add('ယခု SO အပါအဝင် ')
            for product_id in product_ids:
                if product_id in l_qty.keys(): 
                    if cmonth_qty[product_id]['qty'] >= 2 * l_qty[product_id]['qty']:
                    
                        if not self.env['sale.limit.control.qty'].search([('partner_id', '=', partner_id), ('product_id', '=', product_id), ('state', '=', 'unlocked')]): 
                            block = 1                                       
                            block_msg.add(cmonth_qty[product_id]['product_name'] + '- Qty Lock' + '\n')
                            block_msg.add(fields.Datetime.from_string(l_qty[product_id]['month']).strftime('%B %Y') + '\t\t' + 'ယခုလ.' + fields.Datetime.from_string(today).strftime('%B %Y') + '\n')
                            block_msg.add(str(l_qty[product_id]['qty']) +' '+ l_qty[product_id]['uom'].name + '\t\t\t' + str(cmonth_qty[product_id]['qty']) + ' ' + cmonth_qty[product_id]['uom'].name) 
                            end_of_month = today + relativedelta(day=31)
                            vals = {
                                    'partner_id': partner_id,
                                    'state': 'locked',
                                    'product_id': product_id,
                                    'largest_sale_qty_previous': l_qty[product_id]['qty'],
                                    'lock_sale_qty': 2 * l_qty[product_id]['qty'],
                                    'current_sale_qty': cmonth_confirmed_qty[product_id]['qty'] if product_id in cmonth_confirmed_qty.keys() else 0.0,
                                    'date': fields.Datetime.now(),
                                    'expire_date': end_of_month.strftime('%d %b %Y'),
                                    'user': self.env.user.id,
                                }
                            with self.pool.cursor() as cr:
                                env = api.Environment(cr, self.env.uid, self.env.context)
                                env['sale.limit.control.qty'].create(vals)  

                    elif cmonth_qty[product_id]['qty'] > l_qty[product_id]['qty']:
                        warning = 1
                        warning_msg.add(cmonth_qty[product_id]['product_name'] + '၏ Total Sale Qty ' + str(cmonth_qty[product_id]['qty']) + ' သည် အခြေခံ Sale Qty ' + str(l_qty[product_id]['qty']) + ' ထက်ကျော်လွန်နေပါသည်။') 
                        warning_msg.add('Qty Lock သည် ' + str(2 * l_qty[product_id]['qty']) + ' မှ စတင်မည်။') 

            if warning == 1:                
                warning_msg = '\n'.join(warning_msg)
            if block == 1:                               
                raise ValidationError('\n'.join(block_msg))
        return warning, warning_msg 

    def check_product_sale_qty(self, partner_id, company_id, date_to, date_from, today, current_month, order_line, vals):
            # new products added to SO        
            products = self.env['product.product'].browse([line[2]['product_id'] for line in vals.get('order_line', []) if line[0] == 0 and line[2].get('product_id')])
            # updated products of SO 
            update_products = self.env['sale.order.line'].browse([line[1] for line in vals.get('order_line', []) if line[0] == 1 and line[1]]).mapped('product_id')
            products |= update_products            
            product_ids = products.ids
            partner = self.env['res.partner'].browse(partner_id)
            # largest sale qty, and month for previous 12 months excluding current month (confirmed SO)
            l_qty = self.get_month_with_qty(product_ids, partner_id=partner_id, company_id=company_id, date_to=date_to, date_from=date_from)
            # sale qty for current month (confirmed SO) excluding current SO
            cmonth_qty = self.get_month_with_qty(product_ids, partner_id=partner_id, company_id=company_id, date_to=today, date_from=current_month)
            block = 0 
            warning = 0
            warning_msg = OrderedSet()
            if l_qty: 
                # cmonth_confirmed_qty: sale qty for current month (confirmed SO)
                # cmonth_qty:  sale qty for current month including current SO
                if cmonth_qty:        
                    cmonth_confirmed_qty = cmonth_qty.copy() 
                else:
                    cmonth_qty = {}
                    cmonth_confirmed_qty = {}
                product_qty = defaultdict(float)
    
                for line in order_line:
                    if line[0] == 0:
                        line_vals = line[2]
    
                        product_id = line_vals.get('product_id')
                        qty = line_vals.get('product_uom_qty', 0)
                        uom_id = line_vals.get('product_uom_id')
    
                        if product_id:
                            product = self.env['product.product'].browse(product_id)
                            uom = self.env['uom.uom'].browse(uom_id)
    
                            qty = uom._compute_quantity(qty, product.uom_id)
                            product_qty[product_id] += qty
                    
                    elif line[0] == 2:
                        continue
    
                    elif line[0] == 1 and line[2].get('product_uom_qty') or line[2].get('product_uom_id'):
                        sol = self.env['sale.order.line'].browse(line[1])
                        product_id = sol.product_id.id
                        qty = line[2].get('product_uom_qty') if line[2].get('product_uom_qty') else sol.product_uom_qty
                        uom_id = line[2].get('product_uom_id') if line[2].get('product_uom_id') else sol.product_uom_id.id
                        if product_id:
                            uom = self.env['uom.uom'].browse(uom_id)
                            qty = uom._compute_quantity(qty, sol.product_id.uom_id)
                            product_qty[product_id] +=qty
    
                order_lines = [
                    {
                        'product_id': product_id,
                        'product_uom_qty': qty,
                        'product_uom_id': self.env['product.product'].browse(product_id).uom_id,
                        'product_name': self.env['product.product'].browse(product_id).name,
                    }
                    for product_id, qty in product_qty.items()
                ]        
                
                for product_id in product_ids:
                    if product_id in cmonth_qty.keys(): 
                        cmonth_qty[product_id]['qty'] += [line['product_uom_qty'] for line in order_lines if line['product_id'] == product_id][0]
                    else:
                        cmonth_qty[product_id] = {  'month': fields.Datetime.to_datetime(current_month),
                                                    'qty': [line['product_uom_qty'] for line in order_lines if line['product_id'] == product_id][0],
                                                    'uom': self.env['product.product'].browse(product_id).uom_id,
                                                    'product_name': self.env['product.product'].browse(product_id).name,}
                            
                block_msg = OrderedSet() 
                block_msg.add('The SO can not be saved.' + '\n' + 'Customer: ' + partner.name + '\n' + 'Quantity Locked')
                warning_msg.add('ယခု SO အပါအဝင် ')
                for product_id in product_ids:
                    if product_id in l_qty.keys(): 
                        if cmonth_qty[product_id]['qty'] >= 2 * l_qty[product_id]['qty']:
                        
                            if not self.env['sale.limit.control.qty'].search([('partner_id', '=', partner_id), ('product_id', '=', product_id), ('state', '=', 'unlocked')]): 
                                block = 1                                       
                                block_msg.add(cmonth_qty[product_id]['product_name'] + '- Qty Lock' + '\n')
                                block_msg.add(fields.Datetime.from_string(l_qty[product_id]['month']).strftime('%B %Y') + '\t\t' + 'ယခုလ.' + fields.Datetime.from_string(today).strftime('%B %Y') + '\n')
                                block_msg.add(str(l_qty[product_id]['qty']) +' '+ l_qty[product_id]['uom'].name + '\t\t\t' + str(cmonth_qty[product_id]['qty']) + ' ' + cmonth_qty[product_id]['uom'].name)  
                                end_of_month = today + relativedelta(day=31)
                                vals = {
                                        'partner_id': partner_id,
                                        'state': 'locked',
                                        'product_id': product_id,
                                        'largest_sale_qty_previous': l_qty[product_id]['qty'],
                                        'lock_sale_qty': 2 * l_qty[product_id]['qty'],
                                        'current_sale_qty': cmonth_confirmed_qty[product_id]['qty'] if product_id in cmonth_confirmed_qty.keys() else 0.0,
                                        'date': fields.Datetime.now(),
                                        'expire_date': end_of_month.strftime('%d %b %Y'),
                                        'user': self.env.user.id,
                                    }
                                with self.pool.cursor() as cr:
                                    env = api.Environment(cr, self.env.uid, self.env.context)
                                    env['sale.limit.control.qty'].create(vals)  
    
                        elif cmonth_qty[product_id]['qty'] > l_qty[product_id]['qty']:
                        
                            warning = 1
                            warning_msg.add(cmonth_qty[product_id]['product_name'] + '၏ Total Sale Qty ' + str(cmonth_qty[product_id]['qty']) + ' သည် အခြေခံ Sale Qty ' + str(l_qty[product_id]['qty']) + ' ထက်ကျော်လွန်နေပါသည်။') 
                            warning_msg.add('Qty Lock သည် ' + str(2 * l_qty[product_id]['qty']) + ' မှ စတင်မည်။')                                 
                            
                if warning == 1:
                    warning_msg = '\n'.join(warning_msg)
                if block == 1:                               
                    raise ValidationError('\n'.join(block_msg))
            return warning, warning_msg                 
        
    def get_localize_dates(self):
        today_date = fields.Date.today()
        current_month = today_date.replace(day=1)
        local_tz = pytz.timezone('Asia/Yangon')
        utc_tz = pytz.UTC

        date_to = fields.Date.end_of(fields.Date.subtract(current_month, months=1), 'month')
        date_from = fields.Date.subtract(current_month, months=12)       
        
        date_from = local_tz.localize(datetime.combine(date_from, time.min)).astimezone(utc_tz)
        date_to = local_tz.localize(datetime.combine(date_to, time.max)).astimezone(utc_tz)
        today = local_tz.localize(datetime.combine(today_date, time.max)).astimezone(utc_tz)
        current_month = local_tz.localize(datetime.combine(current_month, time.min)).astimezone(utc_tz)

        date_from = date_from.replace(tzinfo=None)
        date_to = date_to.replace(tzinfo=None)
        today = today.replace(tzinfo=None)
        current_month = current_month.replace(tzinfo=None)
        return date_from, date_to, today, current_month
   
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('partner_id'):
                partner_id = vals.get('partner_id')
                company_id = vals.get('company_id')
                partner= self.env['res.partner'].browse(partner_id)
                company = self.env['res.company'].browse(company_id)
                if company.sale_limit_control:
                    msg = OrderedSet()
                    lock = 0
                    
                    # get the product from current SO line
                    product_ids = [line[2]['product_id'] for line in vals['order_line'] if line[0] == 0 and line[2].get('product_id')]                   
                    amt_locked_rec = self.env['sale.limit.control.amount'].search([('partner_id', '=', partner_id), ('state', '=', 'locked')])
                    qty_locked_rec = self.env['sale.limit.control.qty'].search([('partner_id', '=', partner_id), ('state', '=', 'locked'),('product_id', 'in', product_ids)])
                    if amt_locked_rec:
                        lock = 1
                    msg.add(partner.name + ' is locked to save SO as sale amount limit is exceeded')
                    if qty_locked_rec:
                        lock = 1
                        msg.add(partner.name + ' is locked to save SO as sale quantity limit reach(es)/exceed(s) for product(s):')                       
                        for rec in qty_locked_rec:
                            msg.add(rec.product_id.name)
                    
                    if lock == 1:
                        raise ValidationError('\n'.join(msg))   

                    date_from, date_to, today, current_month = self.get_localize_dates()  
                    
                    # get month with largest sales amount for previous 12 months excluding current month from confirmed SO
                    l_month, l_currency, l_amount = self.get_month_with_sales_amount(partner_id, company_id, date_to, date_from)
                    # get sales amount for current month from confirmed SO
                    c_month, c_currency, c_amount = self.get_month_with_sales_amount(partner_id, company_id, today, current_month)
                    c_ttl_amount = c_amount + vals['x_studio_total']       # add total of current SO to current month sales amount

                    if l_amount == 0.0:          # no confirmed SO for previous 12 months 
                        continue
                    elif c_ttl_amount >= 1.5 * l_amount:     # sale amount reaches/exceeds locked amount  

                        if not self.env['sale.limit.control.amount'].search([('partner_id', '=', partner_id), ('state', '=', 'unlocked')]):                                   
                            end_of_month = today + relativedelta(day=31)
                            vals = {
                                'partner_id': partner_id,
                                'state': 'locked',
                                'largest_sale_amt_previous': l_amount,
                                'lock_sale_amt': 2 * l_amount,
                                'current_sale_amt': c_amount,
                                'date': fields.Datetime.now(),
                                'expire_date': end_of_month.strftime('%d %b %Y'),
                                'user': self.env.user.id,
                            }
                            with self.pool.cursor() as cr:
                                env = api.Environment(cr, self.env.uid, self.env.context)
                                env['sale.limit.control.amount'].create(vals)
                            
                            raise ValidationError(_(
                                "The SO can not be saved.\n"
                                "Customer: %s\n\n"
                                "Amount Locked\n\n"
                                "%s\t\t\t%s\n\n"
                                "%s\t\t------>%s\n\n"
                                "ယခင် အများဆုံးတစ်လစာ၏ ၁.၅ ဆ ကန့်သက်ချက် ရောက်နေပါသည်။"
                                )% (partner.name, fields.Datetime.from_string(l_month).strftime('%B %Y'), fields.Datetime.from_string(today).strftime('%B %Y'), l_amount, c_ttl_amount))
                                
                    elif c_ttl_amount > l_amount:   # sale amount exceeds base amount 
                                                            
                        warnings = OrderedSet()
                        warnings.add('ယခု SO အပါအဝင် ယခုလ Total ' + str(c_amount) + ' သည် အခြေခံ ' + str(l_amount) + ' ထက် ကျော်လွန်နေပါသည်။')                        
                        warnings.add('Amount Lock သည် ' + str(1.5 * l_amount) + ' မှ စတင်မည်။')                        
                        vals['lock_warn_msg'] = '\n'.join(warnings) 
                        
                        warning, msg = self.check_product_sale_qty(partner_id, company_id, date_to, date_from,today, current_month, vals.get('order_line'),vals)
                        if warning == 1:
                            vals['qty_lock_warn_msg'] = msg 

                    else:
                        warning, msg = self.check_product_sale_qty(partner_id, company_id, date_to, date_from,today, current_month, vals.get('order_line'),vals) 
                        if warning == 1:
                            vals['qty_lock_warn_msg'] = msg 
                                                                        
                                 
        return super(SaleOrder, self).create(vals_list)
    
    def write(self, vals):
        
        partner = vals.get('partner_id') if vals.get('partner_id') else self.partner_id
        company = vals.get('company_id') if vals.get('company_id') else self.company_id
        if company.sale_limit_control:
            msg = OrderedSet()
            lock = 0
            
            # get the product from current SO line            
            product_ids = self.env['sale.order.line'].browse([line[1] for line in vals.get('order_line', []) if line[0] == 1 and line[1]]).mapped('product_id')
            product_ids |=  self.env['product.product'].browse([line[2]['product_id'] for line in vals.get('order_line',[]) if line[0] == 0 and line[2].get('product_id')])  
            amt_locked_rec = self.env['sale.limit.control.amount'].search([('partner_id', '=', partner.id), ('state', '=', 'locked')])
            qty_locked_rec = self.env['sale.limit.control.qty'].search([('partner_id', '=', partner.id), ('state', '=', 'locked'),('product_id', 'in', product_ids.ids)])
            if amt_locked_rec:
                lock = 1
            msg.add(partner.name + ' is locked to save SO as sale amount limit is exceeded')
            if qty_locked_rec:
                lock = 1
                msg.add(partner.name + ' is locked to save SO as sale quantity limit reach(es)/exceed(s) for product(s):')                       
                for rec in qty_locked_rec:
                    msg.add(rec.product_id.name)
            
            if lock == 1:
                raise ValidationError('\n'.join(msg))                    
            
            date_from, date_to, today, current_month = self.get_localize_dates()
            
            # get month with largest sales amount for previous 12 months excluding current month from confirmed SO
            l_month, l_currency, l_amount = self.get_month_with_sales_amount(partner.id, company.id, date_to, date_from)
            # get sales amount for current month from confirmed SO
            c_month, c_currency, c_amount = self.get_month_with_sales_amount(partner.id, company.id, today, current_month)  
            
            if self.state == 'sale':                    
                c_ttl_amount = c_amount + vals.get('x_studio_total', 0.0) - self.x_studio_total   # add the difference of total of current SO to current month sales amount
            elif self.state == 'draft':
                c_ttl_amount = c_amount + vals.get('x_studio_total', 0.0)                         # add total of current SO to current month sales amount           

            if c_ttl_amount >= 1.5 * l_amount and l_amount > 0.0:     # sale amount reaches/exceeds locked amount  

                if not self.env['sale.limit.control.amount'].search([('partner_id', '=', partner.id), ('state', '=', 'unlocked')]):
                    end_of_month = today + relativedelta(day=31)
                    vals = {
                        'partner_id': partner.id,
                        'state': 'locked',
                        'largest_sale_amt_previous': l_amount,
                        'lock_sale_amt': 2 * l_amount,
                        'current_sale_amt': c_amount,
                        'date': fields.Datetime.now(),
                        'expire_date': end_of_month.strftime('%d %b %Y'),
                        'user': self.env.user.id,
                    }
                    with self.pool.cursor() as cr:
                        env = api.Environment(cr, self.env.uid, self.env.context)
                        env['sale.limit.control.amount'].create(vals)
                    
                    raise ValidationError(_(
                        "The SO can not be saved.\n"
                        "Customer: %s\n\n"
                        "Amount Locked\n\n"
                        "%s\t\t\t%s\n\n"
                        "%s\t\t------->%s\n\n"
                        "ယခင် အများဆုံးတစ်လစာ၏ ၁.၅ ဆ ကန့်သက်ချက် ရောက်နေပါသည်။"
                        )% (partner.name, fields.Datetime.from_string(l_month).strftime('%B %Y'), fields.Datetime.from_string(today).strftime('%B %Y'), l_amount, c_ttl_amount))
                        
            elif c_ttl_amount > l_amount and l_amount > 0.0:   # sale amount exceeds base amount                                        
                warnings = OrderedSet()
                warnings.add('ယခု SO အပါအဝင် ယခုလ Total ' + str(c_amount) + ' သည် အခြေခံ ' + str(l_amount) + ' ထက် ကျော်လွန်နေပါသည်။')                        
                warnings.add('Amount Lock သည် ' + str(1.5 * l_amount) + ' မှ စတင်မည်။')                        
                vals['lock_warn_msg'] = '\n'.join(warnings) 
                
                if vals.get('order_line'):
                    warning, msg = self.check_product_sale_qty(partner.id, company.id, date_to, date_from,today, current_month, vals.get('order_line'),vals)                    
                    if warning == 1:
                        vals['qty_lock_warn_msg'] = msg
                    else:
                        vals['qty_lock_warn_msg'] = ''           
            elif l_amount > 0.0:
                if vals.get('order_line'):
                    warning, msg = self.check_product_sale_qty(partner.id, company.id, date_to, date_from,today, current_month, vals.get('order_line'),vals)
                    if warning ==1:
                        vals['qty_lock_warn_msg'] = msg
                    else:
                        vals['qty_lock_warn_msg'] = ''
        return super(SaleOrder, self).write(vals)   

    def action_confirm(self):
        for rec in self: 
            if rec.company_id.sale_limit_control:
                msg = OrderedSet()
                lock = 0   
                # get product of order line         
                product_ids = [line['product_id'].id for line in rec.order_line]
                amt_locked_rec = self.env['sale.limit.control.amount'].search([('partner_id', '=', rec.partner_id.id), ('state', '=', 'locked')])
                qty_locked_rec = self.env['sale.limit.control.qty'].search([('partner_id', '=', rec.partner_id.id), ('state', '=', 'locked'),('product_id', 'in', product_ids)])
                if amt_locked_rec:
                    lock = 1
                msg.add(rec.partner_id.name + ' is locked to save SO as sale amount limit is exceeded')
                if qty_locked_rec:
                    lock = 1
                    msg.add(rec.partner_id.name + ' is locked to save SO as sale quantity limit reach(es)/exceed(s) for product(s):')                       
                    for record in qty_locked_rec:
                        msg.add(record.product_id.name)
                
                if lock == 1:
                    raise ValidationError('\n'.join(msg)) 

                date_from, date_to, today, current_month = self.get_localize_dates()                
                
                # get month with largest sales amount for previous 12 months excluding current month from confirmed SO
                l_month, l_currency, l_amount = rec.get_month_with_sales_amount(rec.partner_id.id, rec.company_id.id, date_to, date_from)
                # get sales amount for current month from confirmed SO
                c_month, c_currency, c_amount = rec.get_month_with_sales_amount(rec.partner_id.id, rec.company_id.id, today, current_month)    
                c_ttl_amount = c_amount + rec.x_studio_total   # add total of current SO to current month sales amount

                if c_ttl_amount >= 1.5 * l_amount and l_amount > 0.0:     # sale amount reaches/exceeds locked amount   

                    if not self.env['sale.limit.control.amount'].search([('partner_id', '=', rec.partner_id.id), ('state', '=', 'unlocked')]):         
                        end_of_month = today + relativedelta(day=31)
                        vals = {
                            'partner_id': rec.partner_id.id,
                            'state': 'locked',
                            'largest_sale_amt_previous': l_amount,
                            'lock_sale_amt': 2 * l_amount,
                            'current_sale_amt': c_amount,
                            'date': fields.Datetime.now(),
                            'expire_date': end_of_month.strftime('%d %b %Y'),
                            'user': self.env.user.id,
                        }
                        with self.pool.cursor() as cr:
                            env = api.Environment(cr, self.env.uid, self.env.context)
                            env['sale.limit.control.amount'].create(vals)
                        
                        raise ValidationError(_(
                            "The SO can not be confirmed.\n"
                            "Customer: %s\n\n"
                            "Amount Locked\n\n"
                            "%s\t\t\t%s\n\n"
                            "%s\t\t------->%s\n\n"
                            "ယခင် အများဆုံးတစ်လစာ၏ ၁.၅ ဆ ကန့်သက်ချက် ရောက်နေပါသည်။"
                            )% (rec.partner_id.name, fields.Datetime.from_string(l_month).strftime('%B %Y'), fields.Datetime.from_string(today).strftime('%B %Y'), l_amount, c_ttl_amount))
                                
                elif c_ttl_amount > l_amount and l_amount > 0.0:   # sale amount exceeds base amount                                        
                    warnings = OrderedSet()
                    warnings.add('ယခု SO အပါအဝင် ယခုလ Total ' + str(c_amount) + ' သည် အခြေခံ ' + str(l_amount) + ' ထက် ကျော်လွန်နေပါသည်။')                        
                    warnings.add('Amount Lock သည် ' + str(1.5 * l_amount) + ' မှ စတင်မည်။')                        
                    rec['lock_warn_msg'] = '\n'.join(warnings) 
                    
                    if rec.order_line:
                        warning, msg = self.check_product_sale_qty_confirm(rec.partner_id.id, rec.company_id.id, date_to, date_from,today, current_month, rec.order_line)                    
                        if warning == 1:
                            rec['qty_lock_warn_msg'] = msg
                        else:
                            rec['qty_lock_warn_msg'] = ''    

                elif l_amount > 0.0:
                    if rec.order_line:
                        warning, msg = self.check_product_sale_qty_confirm(rec.partner_id.id, rec.company_id.id, date_to, date_from,today, current_month, rec.order_line)
                        if warning ==1:
                            rec['qty_lock_warn_msg'] = msg
                        else:
                            rec['qty_lock_warn_msg'] = ''
            
        return super().action_confirm()                