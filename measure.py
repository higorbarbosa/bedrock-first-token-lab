import os, subprocess, time, boto3
from botocore.awsrequest import AWSRequest
from botocore.auth import SigV4Auth
# Resolve the stack output and verify the API hostname.
region = 'us-east-1'
session = boto3.Session(region_name=region)
stack = session.client('cloudformation').describe_stacks(
    StackName=os.environ['STACK'])['Stacks'][0]
base = next(x['OutputValue'] for x in stack['Outputs'] if x['OutputKey']=='BaseUrl')
api = next(x['PhysicalResourceId'] for x in session.client('cloudformation')
           .list_stack_resources(StackName=os.environ['STACK'])['StackResourceSummaries']
           if x['LogicalResourceId']=='Api')
assert base == 'https://'+api+'.execute-api.us-east-1.amazonaws.com/lab'
# Measure body delivery with an IAM-signed GET request.
def measure(mode):
    url = base + '/' + mode
    req = AWSRequest(method='GET', url=url)
    SigV4Auth(session.get_credentials().get_frozen_credentials(),
              'execute-api', region).add_auth(req)
    headers = ''.join(f'header = "{k}: {v}"\n' for k,v in req.headers.items())
    with subprocess.Popen(['curl','-q','-fsSN','--max-time','35','-K','-',url],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        start = time.perf_counter()
        p.stdin.write(headers.encode())
        p.stdin.close()
        first = p.stdout.read(1)
        first_ms = (time.perf_counter()-start)*1000
        body = first + p.stdout.read()
        total_ms = (time.perf_counter()-start)*1000
        if p.wait() or not body:
            raise RuntimeError('Check the HTTP status and Lambda logs')
        print(f'{mode:12} {first_ms:10.0f} {total_ms:10.0f} {len(body):8}',flush=True)
# Reverse the order for the second pair.
print('Mode           First ms   Total ms    Bytes')
for mode in ['buffered','stream','stream','buffered']:
    measure(mode)
