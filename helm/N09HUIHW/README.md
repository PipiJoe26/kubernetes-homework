# n09hui-hw Helm Chart

Two-tier cloud-native web application (Nginx frontend, Python Flask backend, Python load generator, and HorizontalPodAutoscaler) packaged as a configurable Helm chart.

## Installation & Upgrade

```bash
helm upgrade --install webapp ./helm/N09HUIHW --namespace n09hui --create-namespace
```

## Uninstallation

```bash
helm uninstall webapp --namespace n09hui
```
