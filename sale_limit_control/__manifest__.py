{
    'name': "Sales Limit Control",

    'summary': "Sale Limit Control for Amount and Product Qunatity",

    'description': """
Sale Limit Control
    """,
    'license': 'AGPL-3',
    'author': "Digipower",
    'website': "https://www.digipowermm.com",

    # Categories can be used to filter modules in modules listing
    # Check https://github.com/odoo/odoo/blob/15.0/odoo/addons/base/data/ir_module_category_data.xml
    # for the full list
    'category': 'Uncategorized',
    'version': '19.0.1.0.0',

    # any module necessary for this one to work correctly
    'depends': ['base', 'sale', 'sale_stock', 'stock_dropshipping'],

    # always loaded
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/scheduler_update_sale_limit_control_rec_state.xml',
        'views/res_partner_view.xml',
        'views/res_company_view.xml',
        'views/sale_order_form_view.xml',
    ],    

    # only loaded in demonstration mode
    'demo': [
        # 'demo/demo.xml',
    ],
}

