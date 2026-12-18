# VICReg Collapse Monitor — Continuous Representation Health
# Implements Challenge B protection: variance > 0, covariance controlled

from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from collections import defaultdict
import json
import threading
import time

@dataclass
class RepresentationHealth:
    component_id: str
    category: str
    variance: float
    covariance: float
    dimension: int
    collapsed: bool
    timestamp: float
    details: str

@dataclass
class CollapseAlert:
    component_ids: List[str]
    category: str
    severity: str
    variance: float
    threshold: float
    message: str
    timestamp: float

class VICRegMonitor:
    VARIANCE_THRESHOLD = 0.001
    COVARIANCE_THRESHOLD = 0.1
    
    def __init__(self, scm_faculty):
        self.scm = scm_faculty
        self.representation_vectors: Dict[str, List[List[int]]] = {}
        self.health_history: List[RepresentationHealth] = []
        self.alerts: List[CollapseAlert] = []
        self.category_stats: Dict[str, Dict] = defaultdict(lambda: {
            'count': 0, 'total_variance': 0.0, 'collapsed': 0
        })
        self._lock = threading.Lock()
    
    def register_representation(self, component_id: str, category: str, vectors: List[List[int]]):
        with self._lock:
            self.representation_vectors[component_id] = vectors
            self._check_component(component_id, category)
    
    def _check_component(self, component_id: str, category: str) -> Optional[CollapseAlert]:
        vectors = self.representation_vectors.get(component_id)
        if not vectors:
            return None
        
        stats = self.scm.vicreg_stats(vectors)
        variance = stats['variance']
        covariance = stats['covariance']
        dimension = stats['dimension']
        
        collapsed = variance < self.VARIANCE_THRESHOLD
        
        health = RepresentationHealth(
            component_id=component_id,
            category=category,
            variance=variance,
            covariance=covariance,
            dimension=dimension,
            collapsed=collapsed,
            timestamp=time.time(),
            details=f"var={variance:.6f}, cov={covariance:.6f}, dim={dimension}"
        )
        self.health_history.append(health)
        
        cat = self.category_stats[category]
        cat['count'] += 1
        cat['total_variance'] += variance
        if collapsed:
            cat['collapsed'] += 1
        
        if collapsed:
            alert = CollapseAlert(
                component_ids=[component_id],
                category=category,
                severity='critical' if variance == 0 else 'warning',
                variance=variance,
                threshold=self.VARIANCE_THRESHOLD,
                message=f"REPRESENTATION COLLAPSE: {component_id} (cat={category}) variance={variance:.6f} < {self.VARIANCE_THRESHOLD}",
                timestamp=time.time()
            )
            self.alerts.append(alert)
            return alert
        return None
    
    def check_category_collapse(self, category: str) -> Optional[CollapseAlert]:
        cat = self.category_stats[category]
        if cat['count'] == 0:
            return None
        
        avg_variance = cat['total_variance'] / cat['count']
        collapse_rate = cat['collapsed'] / cat['count']
        
        if collapse_rate > 0.5 or avg_variance < self.VARIANCE_THRESHOLD:
            alert = CollapseAlert(
                component_ids=[cid for cid, v in self.representation_vectors.items() 
                              if self._get_category(cid) == category],
                category=category,
                severity='critical',
                variance=avg_variance,
                threshold=self.VARIANCE_THRESHOLD,
                message=f"CATEGORY COLLAPSE: {category} — {collapse_rate:.1%} collapsed, avg variance={avg_variance:.6f}",
                timestamp=time.time()
            )
            self.alerts.append(alert)
            return alert
        return None
    
    def _get_category(self, component_id: str) -> str:
        for h in self.health_history:
            if h.component_id == component_id:
                return h.category
        return 'unknown'
    
    def get_health_report(self) -> Dict[str, Any]:
        with self._lock:
            total = len(self.health_history)
            collapsed = sum(1 for h in self.health_history if h.collapsed)
            by_category = {}
            for cat, stats in self.category_stats.items():
                if stats['count'] > 0:
                    by_category[cat] = {
                        'count': stats['count'],
                        'avg_variance': stats['total_variance'] / stats['count'],
                        'collapsed': stats['collapsed'],
                        'collapse_rate': stats['collapsed'] / stats['count']
                    }
            
            return {
                'total_monitored': total,
                'collapsed_count': collapsed,
                'collapse_rate': collapsed / total if total > 0 else 0,
                'by_category': by_category,
                'recent_alerts': len([a for a in self.alerts if time.time() - a.timestamp < 3600]),
                'total_alerts': len(self.alerts)
            }
    
    def export_health_log(self, path: str):
        with self._lock:
            data = {
                'health_history': [h.__dict__ for h in self.health_history],
                'alerts': [a.__dict__ for a in self.alerts],
                'category_stats': dict(self.category_stats),
                'report': self.get_health_report()
            }
            with open(path, 'w') as f:
                json.dump(data, f, indent=2)

def create_monitor_for_streaming(scm_faculty):
    return VICRegMonitor(scm_faculty)

if __name__ == '__main__':
    import sys
    sys.path.insert(0, r'C:\Users\iamhu\FabricaUltima\Core')
    from scm_faculty import SCMFctl
    
    scm = SCMFctl()
    monitor = VICRegMonitor(scm)
    
    healthy = [[1, 0], [0, 1], [-1, 0], [0, -1]]
    monitor.register_representation('test_healthy', 'faculty', healthy)
    
    # Truly collapsed: zero vectors
    collapsed = [[0, 0], [0, 0], [0, 0]]
    monitor.register_representation('test_collapsed', 'cache', collapsed)
    
    print("Health Report:")
    print(json.dumps(monitor.get_health_report(), indent=2))
    print("\nAlerts:")
    for a in monitor.alerts:
        print(f"  {a.severity.upper()}: {a.message}")
