from odoo import api, fields, models, _


class ResCompany(models.Model):
    _inherit = 'res.company'

    sale_limit_control = fields.Boolean(string="Sale Limit Control", default = False)