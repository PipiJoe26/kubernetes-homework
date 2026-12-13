# N09HUI – Two-Tier Cloud-Native Web Application (Kubernetes & Helm)

## 1. Application Overview

Ez a projekt egy két-rétegű (two-tier), mikroszolgáltatás-alapú webalkalmazás Kubernetes környezetre, amely automatikus horizontális skálázással (HPA), konfigurálható terhelésgenerátorral és Helm csomagolással rendelkezik.

**Komponensek:**
* **Nginx Frontend (`nginx-frontend`):** Statikus HTML felületet szolgál ki és fordított proxyként (reverse proxy) továbbítja az API kéréseket a backend felé. Konfigurációját és a HTML oldalt `ConfigMap`-ből kapja.
* **Python Backend (`python-backend`):** Flask alapú REST API szerver (`APP_MODE=server`), amely végpontokat biztosít üzenetlekérdezéshez (`/api/message`), példányinformációkhoz (`/api/info`), CPU-intenzív prímszámkereséshez (`/api/compute`) és állapotellenőrzéshez (`/health`).
* **Python Load Generator (`python-load-generator`):** Ugyanabból a Docker image-ből futó háttérfolyamat (`APP_MODE=load-generator`), amely `ConfigMap`-ből olvasott paraméterekkel párhuzamos HTTP kérésekkel terheli a `python-backend` Service-t.

---

## 2. Architecture

```text
+-------------------+       HTTP :30081       +---------------------------+
|   Kliens / User   | ----------------------> |  Nginx Frontend Service   |
| (Böngésző / curl) |                         |       (NodePort: 80)      |
+-------------------+                         +-------------+-------------+
                                                            |
                                                            v
                                              +---------------------------+
                                              |  Nginx Frontend Pod (x1)  |
                                              |  - Statikus index.html    |
                                              |  - Reverse proxy (/api/)  |
                                              +-------------+-------------+
                                                            |
                                              HTTP :5000    |
                                                            v
+---------------------------+    HTTP :5000   +---------------------------+
| Load Generator Pod (x1)   | --------------> |  Python Backend Service   |
| (APP_MODE=load-generator) |                 |     (ClusterIP: 5000)     |
+---------------------------+                 +-------------+-------------+
                                                            |
                                      Load Balancing        |
                                    +-----------------------+-----------------------+
                                    v                                               v
                      +---------------------------+                   +---------------------------+
                      | Python Backend Pod #1     |                   | Python Backend Pod #2..5  |
                      | (APP_MODE=server)         |                   | (APP_MODE=server)         |
                      +---------------------------+                   +---------------------------+
                                    ^                                               ^
                                    +-----------------------+-----------------------+
                                                            |
                                              +---------------------------+
                                              | HorizontalPodAutoscaler   |
                                              | (min: 2, max: 5, CPU 50%) |
                                              +---------------------------+
```

---

## 3. Docker Image Creation

A Python alkalmazás egyetlen közös Docker image-ből (`python-homework`) futtatható `server` és `load-generator` üzemmódban is (az `APP_MODE` környezeti változó vezérli). Az image építése és verziózása egy Dockerrel rendelkező fejlesztői gépen a `python-app/` könyvtárból végezhető el:

```bash
cd python-app

# 1.0 verzió építése, címkézése és feltöltése registry-be
docker build -t python-homework:1.0 .
docker tag python-homework:1.0 <registry-user>/python-homework:1.0
docker push <registry-user>/python-homework:1.0

# 2.0 verzió építése (Rolling Update teszthez)
docker build -t python-homework:2.0 .
docker tag python-homework:2.0 <registry-user>/python-homework:2.0
docker push <registry-user>/python-homework:2.0
```

*(Megjegyzés: Mivel a jump szerveren nincs helyi Docker démon telepítve, a klaszteren a már feltöltött `adoriiii/python-homework:1.0` és `2.0` image-ek kerültek felhasználásra.)*

---

## 4. Kubernetes Deployment (`n09hui` namespace)

A komponensek nyers Kubernetes YAML manifestjei a `k8s-manifests/` könyvtárban találhatók:

```bash
# Dedikált névtér létrehozása
kubectl create namespace n09hui

# Összes erőforrás telepítése
kubectl apply -f k8s-manifests/ -n n09hui

# Erőforrások ellenőrzése
kubectl get all,hpa -n n09hui
```

---

## 5. Load Generation

A terhelésgenerátor paramétereit a `load-generator-config` ConfigMap tárolja (`envFrom` segítségével kerülnek a konténerbe):
* `BACKEND_URL`: `http://python-backend:5000` (a backend belső Kubernetes Service DNS neve)
* `REQUEST_INTERVAL`: várakozási idő a kéréscsomagok között (másodpercben)
* `COMPUTE_DURATION`: egy-egy prímszámkereső kérés futási ideje (másodpercben)
* `CONCURRENT_REQUESTS`: egyszerre indított párhuzamos szálak száma

### Kísérleti beállítások (Low, Medium, High load)
* **Low load:** `REQUEST_INTERVAL: "10"`, `COMPUTE_DURATION: "1"`, `CONCURRENT_REQUESTS: "1"` (alacsony CPU terhelés, ~1–24%, HPA visszaskáláz 2 replikára)
* **Medium load:** `REQUEST_INTERVAL: "3"`, `COMPUTE_DURATION: "5"`, `CONCURRENT_REQUESTS: "3"` (mérsékelt CPU terhelés)
* **High load:** `REQUEST_INTERVAL: "1"`, `COMPUTE_DURATION: "10"`, `CONCURRENT_REQUESTS: "8"` (magas CPU terhelés, >240–450%, HPA felskáláz 5 replikára)

A `ConfigMap` módosítása után a futó konténerek környezeti változóinak frissítéséhez újra kell indítani a Deploymentet:

```bash
kubectl apply -f k8s-manifests/load-generator-configmap.yaml -n n09hui
kubectl rollout restart deployment/python-load-generator -n n09hui
```

---

## 6. Resource Management

| Komponens | CPU Request | CPU Limit | Memory Request | Memory Limit |
| :--- | :---: | :---: | :---: | :---: |
| **Python backend** | `100m` | `500m` | `128Mi` | `256Mi` |
| **Nginx frontend** | `50m` | `250m` | `64Mi` | `128Mi` |
| **Load generator** | `50m` | `200m` | `64Mi` | `128Mi` |

### Elméleti kérdések – Erőforrás-kezelés

1. **Mi a különbség a CPU request és a CPU limit között?**
   * **CPU request:** A garantált minimális CPU-kapacitás (pl. `100m`, azaz 0,1 vCPU), amelyet a `kube-scheduler` lefoglal a konténer számára egy csomóponton. Csak olyan node-ra ütemez Podot, ahol ez a szabad kapacitás rendelkezésre áll.
   * **CPU limit:** Az a felső korlát (pl. `500m`), amelynél több CPU-időt a konténer még akkor sem fogyaszthat, ha a node processzora egyébként terheletlen.

2. **Mi történik, ha egy konténer túllépi a CPU limitjét?**
   * A CPU tömöríthető (compressible) erőforrás. A limit elérésekor a Linux kernel (CFS cgroups) **lefojtja (CPU throttling)** a folyamatot: az alkalmazás lassabban fut tovább, de **nem áll le és nem indul újra**.

3. **Mi történik, ha egy konténer túllépi a memória limitjét?**
   * A memória nem tömöríthető erőforrás. Ha a konténer több memóriát foglal le a limitnél, a kernel Out-Of-Memory (OOM) kezelője azonnal **kilövi a folyamatot (`OOMKilled`)**, és a `kubelet` újraindítja a konténert.

4. **Miért kritikus a CPU request beállítása a HPA működéséhez?**
   * A Horizontal Pod Autoscaler a százalékos CPU-kihasználtságot mindig a konténerek **`CPU request`** értékéhez viszonyítva számítja ki. `CPU request` nélkül a HPA nem tud százalékos kihasználtságot számolni (`<unknown>` állapotban marad), és nem skáláz.

5. **Melyik komponens fogyasztja a legtöbb CPU-t a magas terhelésű kísérlet során és miért?**
   * A **`python-backend`** Podok fogyasztják a legtöbb CPU-t (`346m–478m` Podonként), mivel a `/api/compute` végpont CPU-intenzív prímszámkereső számítást végez. Az `nginx-frontend` csak HTTP kéréseket továbbít (`0m`), a `python-load-generator` pedig hálózati válaszokra vár (`1m–5m`).

---

## 7. Horizontal Pod Autoscaling (HPA)

A `python-hpa` (`autoscaling/v2`) erőforrás figyeli a `python-backend` Deployment CPU-kihasználtságát, és `50%`-os célkihasználtság mellett `2` és `5` replika között szabályozza a példányszámot.

**A CPU request, a CPU utilization és a HPA skálázás kapcsolata:**
A Metrics Server lekérdezi a Podok tényleges CPU-fogyasztását (millicore-ban), és elosztja a konténer `CPU request` (`100m`) értékével. Ha az átlagos kihasználtság meghaladja az `50%`-ot (`50m`), a HPA a $\text{desiredReplicas} = \lceil \text{currentReplicas} \times (\text{currentMetric} / \text{targetMetric}) \rceil$ képlet alapján növeli a replikák számát (legfeljebb 5-ig). Ha a terhelés `50%` alá csökken, az alapértelmezett 5 perces stabilizációs ablak lejárta után visszaállítja a példányszámot 2-re.

```bash
kubectl get hpa -n n09hui -w
kubectl describe hpa python-hpa -n n09hui
kubectl top pods -n n09hui
```

---

## 8. Fault Tolerance & Application Updates

### Hibatűrési kísérletek és elméleti magyarázat
* **Mi a Deployment szerepe?** Deklaratív módon írja le az alkalmazás kívánt állapotát (konténer image, replikaszám, frissítési stratégia), és a `ReplicaSet`-eken keresztül kezeli a Podok életciklusát és gördülő frissítését.
* **Mi a ReplicaSet szerepe?** Folyamatosan figyeli a futó Podok számát, és gondoskodik arról, hogy mindig pontosan a kívánt számú egészséges Pod példány fusson a klaszteren.
* **Mi a Service szerepe?** Stabil virtuális IP-címet és DNS-nevet biztosít a dinamikusan változó IP-című Podok elé, valamint elosztja a beérkező hálózati forgalmat az egészséges (`Ready`) példányok között.
* **Miért nem okoz tartós leállást egy Pod törlése?** A Pod törlésekor (`kubectl delete pod`) a `ReplicaSet` vezérlő azonnal észleli, hogy az aktuális példányszám a kívánt érték alá csökkent, és másodperceken belül elindít egy új Podot. A `Service` eközben kizárólag a megmaradt, egészséges Podokra irányítja a forgalmat.
* **Mi történik a HPA replikaszámmal egy Python Pod törlésekor?** A HPA kívánt replikaszáma (`REPLICAS`) változatlan marad (amíg az átlagos CPU-terhelés nem változik jelentősen), a `ReplicaSet` pedig azonnal pótolja a kiesett példányt, hogy a futó Podok száma újra megegyezzen a HPA által előírt célértékkel.

### Alkalmazás és konfiguráció frissítése
* **Nginx konfiguráció frissítése:** Az `nginx-config` ConfigMap módosítása és a `kubectl rollout restart deployment/nginx-frontend -n n09hui` parancs kiadása után az új HTML oldal azonnal elérhetővé válik.
* **Python backend verziófrissítése (`1.0` -> `2.0`) Rolling Update segítségével:**

```bash
kubectl set image deployment/python-backend python-backend=adoriiii/python-homework:2.0 -n n09hui
kubectl rollout status deployment/python-backend -n n09hui
```

---

## 9. Helm Chart & Automated Deployment

A teljes alkalmazás paraméterezhető Helm chartként a `helm/N09HUIHW/` könyvtárban érhető el.

```bash
# 1. Chart szintaktikai ellenőrzése
helm lint ./helm/N09HUIHW

# 2. Generált Kubernetes manifestek előnézete
helm template webapp ./helm/N09HUIHW -n n09hui

# 3. Telepítés és frissítés automatizált szkripttel
chmod +x deploy.sh
./deploy.sh

# 4. Kiadás állapotának és értékeinek lekérdezése
helm list -n n09hui
helm status webapp -n n09hui
helm get values webapp -n n09hui

# 5. Kiadás eltávolítása
helm uninstall webapp -n n09hui
```

**Mit töröl a `helm uninstall webapp -n n09hui`, és mi történik az `n09hui` namespace-szel?**
A `helm uninstall` eltávolítja a `webapp` kiadáshoz tartozó összes Kubernetes erőforrást (Deploymenteket, Service-eket, ConfigMapeket, HPA-t és a hozzájuk tartozó Podokat). Magát az `n09hui` **namespace-t azonban NEM törli**, így a névtér és az abban lévő egyéb erőforrások érintetlenek maradnak, a `./deploy.sh` futtatásával pedig az alkalmazás bármikor újra telepíthető.

---

## 10. Test Results

### 10.1. Nginx frontend és Python backend kommunikáció, terheléselosztás (`curl`)
```text
$ curl [http://10.254.0.88:30081/api/message](http://10.254.0.88:30081/api/message)
{"application":"Kubernetes homework","message":"Hello from Python!"}

$ curl [http://10.254.0.88:30081/api/info](http://10.254.0.88:30081/api/info)
{"hostname":"python-backend-75cf46fd76-t9c8g","version":"1.0"}

$ curl [http://10.254.0.88:30081/api/info](http://10.254.0.88:30081/api/info)
{"hostname":"python-backend-75cf46fd76-d4mlg","version":"1.0"}

$ curl "[http://10.254.0.88:30081/api/compute?seconds=3](http://10.254.0.88:30081/api/compute?seconds=3)"
{"calculation":"prime numbers","execution_time":3.04,"hostname":"python-backend-75cf46fd76-t9c8g","result":29641}
```
```
kube@jump:~/work/N09HUI$ curl http://10.254.0.88:30081
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Kubernetes Homework - Two-Tier Web Application</title>
    <style>
        body { font-family: Arial, sans-serif; max-width: 700px; margin: 40px auto; padding: 0 20px; }
        button { padding: 10px 16px; margin: 5px 5px 15px 0; cursor: pointer; font-size: 14px; }
        pre { background: #f4f4f4; padding: 15px; border-radius: 5px; overflow-x: auto; }
    </style>
</head>
<body>
    <h1>Kubernetes Homework - Two-Tier Web Application</h1>
    <p>Nginx Frontend + Python Backend (Deployed via Helm)</p>
    <div>
        <button onclick="callApi('/api/message')">Get Message (/api/message)</button>
        <button onclick="callApi('/api/info')">Get Backend Info (/api/info)</button>
        <button onclick="callApi('/api/compute?seconds=3')">Run Compute 3s (/api/compute)</button>
    </div>
    <h3>Response:</h3>
    <pre id="output">Click a button above to test the Python backend...</pre>
    <script>
        async function callApi(endpoint) {
            const output = document.getElementById('output');
            output.textContent = 'Loading...';
            try {
                const response = await fetch(endpoint);
                const data = await response.json();
                output.textContent = JSON.stringify(data, null, 2);
            } catch (err) {
                output.textContent = 'Error: ' + err;
            }
        }
    </script>
</body>
</html>
```

### 10.2. Erőforrás-fogyasztás terhelés alatt (`kubectl top pods`)
```text
$ kubectl top pods -n n09hui
NAME                                     CPU(cores)   MEMORY(bytes)
nginx-frontend-9ff5fbb8f-b7n75           0m           7Mi
python-backend-75cf46fd76-88lvr          346m         27Mi
python-backend-75cf46fd76-d4mlg          406m         27Mi
python-backend-75cf46fd76-j6584          478m         27Mi
python-backend-75cf46fd76-t9c8g          1m           27Mi
python-load-generator-77544ffbcd-z4hz6   5m           28Mi
```

### 10.3. HPA felskálázás (2 -> 5 replika) és visszaskálázás (5 -> 2 replika)
```text
$ kubectl get hpa -n n09hui -w
NAME         REFERENCE                   TARGETS        MINPODS   MAXPODS   REPLICAS   AGE
python-hpa   Deployment/python-backend   cpu: 79%/50%   2         5         2          169m
python-hpa   Deployment/python-backend   cpu: 209%/50%   2         5         4          170m
python-hpa   Deployment/python-backend   cpu: 246%/50%   2         5         5          170m
python-hpa   Deployment/python-backend   cpu: 143%/50%   2         5         5          170m
python-hpa   Deployment/python-backend   cpu: 42%/50%    2         5         5          170m
python-hpa   Deployment/python-backend   cpu: 15%/50%    2         5         5          171m
python-hpa   Deployment/python-backend   cpu: 7%/50%     2         5         5          171m
python-hpa   Deployment/python-backend   cpu: 5%/50%     2         5         5          173m
python-hpa   Deployment/python-backend   cpu: 8%/50%     2         5         5          175m
python-hpa   Deployment/python-backend   cpu: 7%/50%     2         5         3          175m
python-hpa   Deployment/python-backend   cpu: 24%/50%    2         5         2          176m
python-hpa   Deployment/python-backend   cpu: 1%/50%     2         5         2          176m
```

### 10.4. Rolling Update (`1.0` -> `2.0`)
```text
$ kubectl rollout status deployment/python-backend -n n09hui
deployment "python-backend" successfully rolled out

$ curl [http://10.254.0.88:30081/api/info](http://10.254.0.88:30081/api/info)
{"hostname":"python-backend-664f9f5fd9-hr27d","version":"2.0"}
```

### 10.5. Helm telepítés és frissítés (`./deploy.sh`)
```text
$ ./deploy.sh
Deploying/upgrading Helm release 'webapp' into namespace 'n09hui'...
Release "webapp" has been upgraded. Happy Helming!
NAME: webapp
LAST DEPLOYED: Fri Dec 11 16:46:33 2026
NAMESPACE: n09hui
STATUS: deployed
REVISION: 2
TEST SUITE: None
```
