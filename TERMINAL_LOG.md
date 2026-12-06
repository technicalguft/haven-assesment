# TERMINAL_LOG.md

B0 evidence from a local kind cluster. How each block was produced:

- **Captured by redirecting the command's output to a file, then included here unchanged:** both
  `kubectl -n haven describe pod -l app=photo-api` outputs, the "After" `kubectl -n haven get pods`
  and the "After" `curl` response.
- **Transcribed by hand from the console output of the same run (not re-captured):** the "Before"
  `kubectl -n haven get pods` lines and the "Before" application log.

Nothing here was invented. The "$ …" lines are labels showing which command produced each block.

## Before (original `k8s/` manifests)

Commands: `kubectl delete ns haven`, `kubectl apply -f k8s/`, wait ~75s, then:

```
$ kubectl -n haven get pods
NAME                         READY   STATUS    RESTARTS      AGE
photo-api-79bbb4455c-jnlqv   0/1     Running   1 (30s ago)   76s

$ kubectl -n haven describe pod -l app=photo-api
Name:             photo-api-79bbb4455c-jnlqv
Namespace:        haven
Priority:         0
Service Account:  photo-api
Node:             haven-control-plane/172.18.0.2
Start Time:       Sun, 06 Dec 2026 13:19:35 +0000
Labels:           app=photo-api
                  pod-template-hash=79bbb4455c
Annotations:      <none>
Status:           Running
IP:               10.244.0.7
IPs:
  IP:           10.244.0.7
Controlled By:  ReplicaSet/photo-api-79bbb4455c
Containers:
  photo-api:
    Container ID:   containerd://294324db5aaf6bea33cc3e8e0697747ea8e9e80b3623ba095f52d69f19fb9573
    Image:          haven/photo-api:dev
    Image ID:       docker.io/library/import-2026-12-06@sha256:bc9c007ed5500eeb0c64d319f2c89229814b457bc0b333ff5e3f92b7c3d8344b
    Port:           8080/TCP
    Host Port:      0/TCP
    State:          Running
      Started:      Sun, 06 Dec 2026 13:20:21 +0000
    Last State:     Terminated
      Reason:       Error
      Exit Code:    137
      Started:      Sun, 06 Dec 2026 13:19:36 +0000
      Finished:     Sun, 06 Dec 2026 13:20:21 +0000
    Ready:          False
    Restart Count:  1
    Liveness:       http-get http://:8080/health delay=5s timeout=1s period=5s successThreshold=1 failureThreshold=3
    Readiness:      http-get http://:8080/health delay=0s timeout=1s period=5s successThreshold=1 failureThreshold=3
    Environment:    <none>
    Mounts:
      /var/run/secrets/kubernetes.io/serviceaccount from kube-api-access-hjrxq (ro)
Conditions:
  Type                        Status
  PodReadyToStartContainers   True 
  Initialized                 True 
  Ready                       False 
  ContainersReady             False 
  PodScheduled                True 
Volumes:
  kube-api-access-hjrxq:
    Type:                    Projected (a volume that contains injected data from multiple sources)
    TokenExpirationSeconds:  3607
    ConfigMapName:           kube-root-ca.crt
    Optional:                false
    DownwardAPI:             true
QoS Class:                   BestEffort
Node-Selectors:              <none>
Tolerations:                 node.kubernetes.io/not-ready:NoExecute op=Exists for 300s
                             node.kubernetes.io/unreachable:NoExecute op=Exists for 300s
Events:
  Type     Reason     Age                From               Message
  ----     ------     ----               ----               -------
  Normal   Scheduled  76s                default-scheduler  Successfully assigned haven/photo-api-79bbb4455c-jnlqv to haven-control-plane
  Normal   Pulled     30s (x2 over 75s)  kubelet            spec.containers{photo-api}: Container image "haven/photo-api:dev" already present on machine and can be accessed by the pod
  Normal   Created    30s (x2 over 75s)  kubelet            spec.containers{photo-api}: Container created
  Normal   Started    30s (x2 over 75s)  kubelet            spec.containers{photo-api}: Container started
  Warning  Unhealthy  30s (x3 over 75s)  kubelet            spec.containers{photo-api}: Readiness probe failed: Get "http://10.244.0.7:8080/health": dial tcp 10.244.0.7:8080: connect: connection refused
  Warning  Unhealthy  15s (x6 over 70s)  kubelet            spec.containers{photo-api}: Liveness probe failed: HTTP probe failed with statuscode: 404
  Normal   Killing    15s (x2 over 60s)  kubelet            spec.containers{photo-api}: Container photo-api failed liveness probe, will be restarted
  Warning  Unhealthy  5s (x16 over 74s)  kubelet            spec.containers{photo-api}: Readiness probe failed: HTTP probe failed with statuscode: 404
```

Application log from the same pod, transcribed from the console output of that run
(`kubectl -n haven logs -l app=photo-api --tail=5`; blank lines are as printed):

```

10.244.0.1 "GET /health HTTP/1.1" 404 -
config load failed: HTTP 403 from the Kubernetes API: {"kind":"Status","apiVersion":"v1","metadata":{},"status":"Failure","message":"configmaps \"haven-config\" is forbidden: User \"system:serviceaccount:haven:photo-api\" cannot get resource \"configmaps\" in API group \"\" in the namespace \"haven\"","reason":"Forbidden","details":{"name":"haven-config","kind":"configmaps"},"code":403}

10.244.0.1 "GET /health HTTP/1.1" 404 -
```

## After (fixed `k8s/` manifests, `kubectl apply -f k8s/`)

```
$ kubectl -n haven get pods
NAME                         READY   STATUS    RESTARTS   AGE
photo-api-86dbdcb456-x8zhp   1/1     Running   0          64s

$ kubectl -n haven describe pod -l app=photo-api
Name:             photo-api-86dbdcb456-x8zhp
Namespace:        haven
Priority:         0
Service Account:  photo-api
Node:             haven-control-plane/172.18.0.2
Start Time:       Sun, 06 Dec 2026 13:21:18 +0000
Labels:           app=photo-api
                  pod-template-hash=86dbdcb456
Annotations:      <none>
Status:           Running
IP:               10.244.0.8
IPs:
  IP:           10.244.0.8
Controlled By:  ReplicaSet/photo-api-86dbdcb456
Containers:
  photo-api:
    Container ID:   containerd://758216759e5e3038a30a70bf4a435c17e7441d84bdb727509beba0c74aba5fe3
    Image:          haven/photo-api:dev
    Image ID:       docker.io/library/import-2026-12-06@sha256:bc9c007ed5500eeb0c64d319f2c89229814b457bc0b333ff5e3f92b7c3d8344b
    Port:           8080/TCP
    Host Port:      0/TCP
    State:          Running
      Started:      Sun, 06 Dec 2026 13:21:19 +0000
    Ready:          True
    Restart Count:  0
    Liveness:       http-get http://:8080/healthz delay=5s timeout=1s period=5s successThreshold=1 failureThreshold=3
    Readiness:      http-get http://:8080/ready delay=2s timeout=1s period=5s successThreshold=1 failureThreshold=3
    Environment:    <none>
    Mounts:
      /var/run/secrets/kubernetes.io/serviceaccount from kube-api-access-4jcbj (ro)
Conditions:
  Type                        Status
  PodReadyToStartContainers   True 
  Initialized                 True 
  Ready                       True 
  ContainersReady             True 
  PodScheduled                True 
Volumes:
  kube-api-access-4jcbj:
    Type:                    Projected (a volume that contains injected data from multiple sources)
    TokenExpirationSeconds:  3607
    ConfigMapName:           kube-root-ca.crt
    Optional:                false
    DownwardAPI:             true
QoS Class:                   BestEffort
Node-Selectors:              <none>
Tolerations:                 node.kubernetes.io/not-ready:NoExecute op=Exists for 300s
                             node.kubernetes.io/unreachable:NoExecute op=Exists for 300s
Events:
  Type    Reason     Age   From               Message
  ----    ------     ----  ----               -------
  Normal  Scheduled  64s   default-scheduler  Successfully assigned haven/photo-api-86dbdcb456-x8zhp to haven-control-plane
  Normal  Pulled     63s   kubelet            spec.containers{photo-api}: Container image "haven/photo-api:dev" already present on machine and can be accessed by the pod
  Normal  Created    63s   kubelet            spec.containers{photo-api}: Container created
  Normal  Started    63s   kubelet            spec.containers{photo-api}: Container started

$ kubectl -n haven port-forward svc/photo-api 18082:80   # then: curl localhost:18082/
{"service": "photo-api", "config": {"max_upload_mb": "25", "region": "us-east-1"}}
HTTP 200
```
