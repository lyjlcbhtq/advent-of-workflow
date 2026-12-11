"""Run the official Windows Dapr binaries on loopback with a local SQLite actor store."""
import json
import os
from pathlib import Path

import socket
import subprocess
import sys
import time


case = Path(__file__).resolve().parent
tmp = Path(os.environ['TEMP'])
tools = Path(os.environ.get('ADVENT_DAPR_BIN', tmp/'tools'))
base = tmp / 'letter-runtime'
cfg = base / 'resources'
cfg.mkdir(parents=True, exist_ok=True)
db = (base/'actors.sqlite').as_posix()
state = cfg / 'statestore.yaml'
state.write_text(f"""apiVersion: dapr.io/v1alpha1
kind: Component
metadata:
  name: statestore
spec:
  type: state.sqlite
  version: v1
  metadata:
  - name: connectionString
    value: "{db}"
  - name: actorStateStore
    value: "true"
""", encoding='utf-8')
procs=[]
logs=[]
def start(name, args, env=None):
    log=(base/f"{name}.log").open("w",encoding="utf-8")
    logs.append(log)
    p=subprocess.Popen([str(tools/f"{name}.exe"),*args], cwd=base,env=env or os.environ, stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    procs.append(p)
def wait_port(port, sec=30):
    deadline=time.time()+sec
    while time.time()<deadline:
        for p in procs:
            if p.poll() is not None:
                raise RuntimeError(f"A service exited ({p.returncode}). Inspect diagnostic logs in {base}.")
        try:
            with socket.create_connection(("127.0.0.1",port),timeout=.5): return
        except OSError: time.sleep(.3)
    raise TimeoutError(port)
def main():
    (base/'finished').unlink(missing_ok=True)
    addr='127.0.0.1'
    local=['--listen-address',addr,'--healthz-listen-address',addr,'--enable-metrics=false']
    start('placement',[*local,'--port','16505','--initial-cluster','dapr-placement-0=127.0.0.1:18201','--healthz-port','17850'])
    start('scheduler',[*local,'--mode','standalone','--port','16506','--override-broadcast-host-port','127.0.0.1:16506','--healthz-port','17851','--etcd-client-port','12379','--etcd-initial-cluster','dapr-scheduler-server-0=http://localhost:12380','--etcd-data-dir',str(base/'scheduler'),'--etcd-space-quota','60Mi'])
    wait_port(16505); wait_port(16506)
    start('daprd',['--app-id','letter-tube','--mode','standalone','--resources-path',str(cfg),'--placement-host-address','127.0.0.1:16505','--scheduler-host-address','127.0.0.1:16506','--dapr-http-port','16500','--dapr-grpc-port','16501','--dapr-listen-addresses',addr,'--dapr-internal-grpc-listen-address',addr,'--dapr-internal-grpc-port','16502','--enable-metrics=false'])
    wait_port(16500)
    env=os.environ.copy()
    env.update(DEVDASHBOARD_MODE='aspire',DEVDASHBOARD_APP_COUNT='1',DEVDASHBOARD_APP_0_ID='letter-tube',DEVDASHBOARD_APP_0_DAPR_HTTP='http://127.0.0.1:16500',DEVDASHBOARD_APP_0_DAPR_GRPC='127.0.0.1:16501',DEVDASHBOARD_NO_PROMOTION='true')
    start('diagrid-dev-dashboard',['--port','9090','--bind',addr,'--no-open','--statestore',str(state)],env)
    wait_port(9090)
    env.update(DAPR_GRPC_PORT='16501',DAPR_HTTP_PORT='16500',DAPR_GRPC_ENDPOINT='127.0.0.1:16501',DAPR_API_METHOD_INVOCATION_PROTOCOL='grpc')
    args=[sys.executable,str(case/'app.py'),'--instance',os.environ.get('ADVENT_INSTANCE','letter-l0042')]
    result=subprocess.run(args,env=env,timeout=135,stdout=subprocess.PIPE,text=True,encoding='utf-8')
    if result.returncode:
        raise RuntimeError(f"Workflow SDK exited {result.returncode}")
    payload=json.loads(result.stdout)
    assert payload['giftCode']=='GIFT-BIK-0042' and payload['niceScore']==92
    (case/'evidence').mkdir(exist_ok=True)
    (case/'evidence'/'workflow-output.json').write_text(json.dumps(payload,indent=2)+'\n',encoding='utf-8')
    print('Verified workflow completed. Dashboard open on http://127.0.0.1:9090',flush=True)
    for _ in range(600):
        if (base/'finished').exists(): break
        time.sleep(1)
if __name__=='__main__':
    try:
        main()
    finally:
        for p in reversed(procs):
            if p.poll() is None: p.terminate()
        for p in procs: p.wait(timeout=10)
        for log in logs: log.close()
