from odoo import models, fields, api, _
from odoo.tools import float_is_zero, float_compare, float_round
from odoo.exceptions import ValidationError


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'  

    # @api.model_create_multi
    # def create(self, vals_list):
    #     for vals in vals_list:
    #         self.env['sale.order'].browse(vals.get('order_id')).partner_id