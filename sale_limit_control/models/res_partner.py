from odoo import models, fields, api
from pytz import timezone, UTC
from dateutil.relativedelta import relativedelta
from datetime import date, datetime



class ResPartner(models.Model):
    _inherit = "res.partner"

    sale_limit_qty_ids = fields.One2many("sale.limit.control.qty", "partner_id" )
    sale_limit_qty_locked_ids = fields.One2many("sale.limit.control.qty", compute = '_compute_sale_limit_qty_ids')
    sale_limit_qty_unlocked_ids = fields.One2many("sale.limit.control.qty", compute = '_compute_sale_limit_qty_ids')
    sale_limit_qty_expired_ids = fields.One2many("sale.limit.control.qty", compute = '_compute_sale_limit_qty_ids')    
    sale_limit_amount_ids = fields.One2many("sale.limit.control.amount", "partner_id")
    sale_limit_amount_locked_ids = fields.One2many("sale.limit.control.amount", compute = '_compute_sale_limit_amount_ids')
    sale_limit_amount_unlocked_ids = fields.One2many("sale.limit.control.amount", compute = '_compute_sale_limit_amount_ids')
    sale_limit_amount_expired_ids = fields.One2many("sale.limit.control.amount", compute = '_compute_sale_limit_amount_ids')

    @api.depends('user_id')
    def _compute_user_check(self): 
        self.check_user = False 
        # only users in sale limit control group can unlock/delete sale limit control records
        if self.env.user.has_group('sale_limit_control.group_sale_limit_control'): 
                self.check_user = True 
        
    check_user=fields.Boolean(string='user', compute='_compute_user_check')
    

    @api.depends('sale_limit_qty_ids')
    def _compute_sale_limit_qty_ids(self):
        for rec in self:
            rec.sale_limit_qty_locked_ids = rec.sale_limit_qty_ids.filtered(lambda m: m.state == 'locked')
            rec.sale_limit_qty_unlocked_ids = rec.sale_limit_qty_ids.filtered(lambda m: m.state == 'unlocked')
            rec.sale_limit_qty_expired_ids = rec.sale_limit_qty_ids.filtered(lambda m: m.state == 'expired') 
    
    @api.depends('sale_limit_amount_ids')
    def _compute_sale_limit_amount_ids(self):
        for rec in self:
            rec.sale_limit_amount_locked_ids = rec.sale_limit_amount_ids.filtered(lambda m: m.state == 'locked')
            rec.sale_limit_amount_unlocked_ids = rec.sale_limit_amount_ids.filtered(lambda m: m.state == 'unlocked')
            rec.sale_limit_amount_expired_ids = rec.sale_limit_amount_ids.filtered(lambda m: m.state == 'expired') 
    

class SaleLimitControlQty(models.Model):
    _name = "sale.limit.control.qty"

    partner_id = fields.Many2one("res.partner")
    state = fields.Selection([('locked', 'Locked'), ('unlocked', 'Unlocked'), ('expired', 'Expired')])
    product_id = fields.Many2one('product.product', string="Product")
    largest_sale_qty_previous = fields.Float(string="Largest Sales Amount")
    lock_sale_qty = fields.Float(string="Locked Sales Amount")
    current_sale_qty = fields.Float(string="Current Month Sales Amount")
    date = fields.Datetime(string="Locked Date")
    unlock_date = fields.Datetime(string="Unlocked Date")
    expire_date = fields.Char(string="Expire Date")
    user = fields.Many2one("res.users")

    def unlock_locked_record(self):
        for rec in self:
            local = self.env.context.get('tz', 'Asia/Yangon')
            local_tz = timezone(local)
            current_date = UTC.localize(fields.Datetime.now(), is_dst=True).astimezone(tz=local_tz)
            today = current_date.date()
            rec.state = 'unlocked'
            rec.unlock_date = fields.Datetime.now()
            rec.expire_date = today.strftime('%d %b %Y')
            rec.with_context(allowed_company_ids=self.env.user.company_ids.ids).write({
    'user': self.env.user.id})

    # scheduler for updating state of sale_limit_control_qty record state
    # if today is the first day of a month, set state of locked and locked records to 'expired'
    # if today is the next day of unlocked records, set state of that unlocked to 'locked'
    def update_sale_limit_control_qty_state(self):
        local = self.env.context.get('tz', 'Asia/Yangon')
        local_tz = timezone(local)
        current_date = UTC.localize(fields.Datetime.now(), is_dst=True).astimezone(tz=local_tz)
        today = current_date.date()
        end_of_month = today + relativedelta(day=31)
        if today.day == 1:
            records = self.env['sale.limit.control.qty'].search([('state', '!=', 'expired')])
            if records:
                records.write({'state': 'expired', 'user': self.env.user.id})
        else:
            records =self.env['sale.limit.control.qty'].search([('state', '=', 'unlocked')])
            if records:
                for rec in records:
                    if rec.unlock_date.day == today.day - 1:
                        rec.write({'state': 'locked', 'user': self.env.user.id, 'expire_date': end_of_month.strftime('%d %b %Y')})
        
class SaleLimitControlAmount(models.Model):
    _name = "sale.limit.control.amount"

    partner_id = fields.Many2one("res.partner")
    state = fields.Selection([('locked', 'Locked'), ('unlocked', 'Unlocked'), ('expired', 'Expired')])
    largest_sale_amt_previous = fields.Float(string="Largest Sales Amount")
    lock_sale_amt = fields.Float(string="Locked Sales Amount")
    current_sale_amt = fields.Float(string="Current Month Sales Amount")
    date = fields.Datetime(string="Locked Date")
    unlock_date = fields.Datetime(string="Unlocked Date")
    expire_date = fields.Char(string="Expire Date") 
    user = fields.Many2one("res.users")

    def unlock_locked_record(self):
        for rec in self:
            local = self.env.context.get('tz', 'Asia/Yangon')
            local_tz = timezone(local)
            current_date = UTC.localize(fields.Datetime.now(), is_dst=True).astimezone(tz=local_tz)
            today = current_date.date()
            rec.state = 'unlocked' 
            rec.unlock_date = fields.Datetime.now()
            rec.expire_date = today.strftime('%d %b %Y')           
            rec.with_context(allowed_company_ids=self.env.user.company_ids.ids).write({
    'user': self.env.user.id})

    def update_sale_limit_control_amount_state(self):
        local = self.env.context.get('tz', 'Asia/Yangon')
        local_tz = timezone(local)
        current_date = UTC.localize(fields.Datetime.now(), is_dst=True).astimezone(tz=local_tz)
        today = current_date.date()
        end_of_month = today + relativedelta(day=31)
        if today.day == 1:
            records = self.env['sale.limit.control.amount'].search([('state', '!=', 'expired')])
            if records:
                records.write({'state': 'expired', 'user': self.env.user.id, })
        else:
            records =self.env['sale.limit.control.amount'].search([('state', '=', 'unlocked')])
            if records:
                for rec in records:
                    if rec.unlock_date.day == today.day - 1:
                        rec.write({'state': 'locked', 'user': self.env.user.id, 'expire_date': end_of_month.strftime('%d %b %Y')})
