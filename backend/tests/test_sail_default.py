from test_performance import post
from test_foundation import employee

def test_employee_default_sail_login(admin):
    role=post(admin,'/api/v1/performance/workflow/security/roles',{'name':'SAIL test'})
    emp=post(admin,'/api/v1/employees',employee('E123456'))
    post(admin,'/api/v1/accounts',{'employee_id':emp['id'],'role_id':role['id'],'scope':'self'})
    response=admin.post('/api/v1/auth/login',json={'identifier':'E123456','password':'E123456'})
    assert response.status_code==200,response.text
