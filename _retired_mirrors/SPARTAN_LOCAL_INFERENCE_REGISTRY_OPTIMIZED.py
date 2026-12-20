#!/usr/bin/env python3
"""
Optimized Dynamic Local Model Discovery and Selection
Unified cognitive resource for Spartan - uses working models
"""

from __future__ import annotations

import json
import urllib.request
import urllib.error
import time
from typing import Any, Dict, List, Optional
from dataclasses import dataclass
from datetime import datetime, timezone

def _native_generation():
    from pathlib import Path
    import sys
    root=Path(__file__).resolve().parent
    for folder in (root/"ROOT_M001_HYBRID_SYSTEM_PORTAL_R001_20261201",root/"ROOT_M001_SPARTAN_GADFLY_NEMOTRON_HYBRID_FACULTY_R001_20261201"):
        if str(folder) not in sys.path:sys.path.insert(0,str(folder))
    from auto_inference import invoke_native_generation, BINDING, GENERATION_CONTEXT_FLOOR
    return invoke_native_generation,BINDING,GENERATION_CONTEXT_FLOOR

@dataclass
class LocalModel:
    name: str
    size_gb: float
    context_length: int  # declared native capacity; zero means unknown
    capabilities: List[str]
    speed_tier: str  # fast, medium, slow, very_slow
    last_loaded: Optional[str] = None
    vram_gb: float = 0.0
    reliability_score: float = 1.0
    resident_context_length: Optional[int] = None

class LocalInferenceRegistry:
    """Optimized dynamic discovery and selection of local inference models"""
    
    # Pre-defined model profiles based on actual testing
    MODEL_PROFILES = {
        "llama3.2:1b": {"speed": "fast", "caps": ["general", "instruction_following", "chat", "quick_reasoning"], "size_gb": 1.2},
        "deepseek-r1:1.5b": {"speed": "medium", "caps": ["reasoning", "coding", "math", "analysis"], "size_gb": 1.0},
        "oracle-text:3b": {"speed": "medium", "caps": ["text_generation", "analysis", "instruction_following"], "size_gb": 1.9},
        "nemotron-3-nano:4b": {"speed": "slow", "caps": ["reasoning", "coding", "analysis", "instruction_following"], "size_gb": 2.6},
        "nemotron-3-nano:30b": {"speed": "very_slow", "caps": ["complex_reasoning", "coding", "analysis"], "size_gb": 22.6},
        "nomic-embed-text:latest": {"speed": "fast", "caps": ["embedding"], "size_gb": 0.3},
    }
    
    SPEED_ORDER = {"fast": 4, "medium": 3, "slow": 2, "very_slow": 1}
    
    def __init__(self, ollama_host: str = "http://localhost:11434"):
        self.ollama_host = ollama_host
        self.models: Dict[str, LocalModel] = {}
        self.loaded_models: List[str] = []
        self.discovery_history: List[Dict] = []
        self._initialize_from_profiles()
    
    def _initialize_from_profiles(self):
        """Initialize models from known profiles"""
        for name, profile in self.MODEL_PROFILES.items():
            self.models[name] = LocalModel(
                name=name,
                size_gb=profile["size_gb"],
                context_length=_native_generation()[1]['models'].get(name,{}).get('context_length',0),
                capabilities=profile["caps"],
                speed_tier=profile["speed"]
            )
    
    def discover_models(self) -> List[LocalModel]:
        """Discover all available local models via Ollama API"""
        try:
            req = urllib.request.Request(
                f"{self.ollama_host}/api/tags",
                headers={"User-Agent": "Spartan/LocalInference/1.0"}
            )
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode())
                
            models = []
            for m in data.get('models', []):
                name = m.get('name', '')
                if name in self.MODEL_PROFILES:
                    profile = self.MODEL_PROFILES[name]
                    model = LocalModel(
                        name=name,
                        size_gb=m.get('size', 0) / 1024**3,
                        context_length=_native_generation()[1]['models'].get(name,{}).get('context_length',0),
                        capabilities=profile["caps"],
                        speed_tier=profile["speed"]
                    )
                else:
                    size_gb = m.get('size', 0) / 1024**3
                    model = LocalModel(
                        name=name,
                        size_gb=size_gb,
                        context_length=_native_generation()[1]['models'].get(name,{}).get('context_length',0),
                        capabilities=["general"],
                        speed_tier="medium"
                    )
                models.append(model)
                self.models[name] = model
            
            self.discovery_history.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "count": len(models),
                "models": [m.name for m in models]
            })
            
            return models
        except Exception as e:
            print(f"Discovery error: {e}")
            return list(self.models.values())
    
    def get_loaded_models(self) -> List[LocalModel]:
        """Get currently loaded models"""
        try:
            req = urllib.request.Request(
                f"{self.ollama_host}/api/ps",
                headers={"User-Agent": "Spartan/LocalInference/1.0"}
            )
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode())
                
            loaded = []
            self.loaded_models = []
            for m in data.get('models', []):
                name = m.get('name')
                self.loaded_models.append(name)
                if name in self.models:
                    model = self.models[name]
                    model.last_loaded = datetime.now(timezone.utc).isoformat()
                    model.vram_gb = m.get('size_vram', 0) / 1024**3
                    model.resident_context_length = m.get('context_length')
                    loaded.append(model)
            return loaded
        except Exception as e:
            print(f"Loaded models error: {e}")
            return []
    
    def select_model(self, task: str = "", required_caps: List[str] = None, 
                     max_size_gb: float = None, prefer_loaded: bool = True,
                     prefer_speed: bool = True) -> Optional[LocalModel]:
        """Select best model for task"""
        
        _,binding,floor=_native_generation()
        candidates = [m for m in self.models.values() if m.name in binding['models'] and m.context_length>=floor and 'completion' in binding['models'][m.name].get('capabilities',[])]
        
        # Filter by capabilities
        if required_caps:
            candidates = [m for m in candidates if all(c in m.capabilities for c in required_caps)]
        
        # Filter by size
        if max_size_gb:
            candidates = [m for m in candidates if m.size_gb <= max_size_gb]
        
        # Prefer loaded models
        if prefer_loaded:
            loaded = [m for m in candidates if m.name in self.loaded_models]
            if loaded:
                candidates = loaded
        
        # Prefer speed
        if prefer_speed:
            candidates.sort(key=lambda m: self.SPEED_ORDER.get(m.speed_tier, 0), reverse=True)
        
        # Score by reliability
        for m in candidates:
            m.reliability_score = self._calculate_reliability(m)
        
        if candidates:
            return max(candidates, key=lambda m: m.reliability_score)
        return None
    
    def _calculate_reliability(self, model: LocalModel) -> float:
        base = 0.5
        if model.last_loaded:
            base += 0.3
        # Speed bonus
        speed_bonus = {"fast": 0.2, "medium": 0.1, "slow": 0.0, "very_slow": -0.1}
        base += speed_bonus.get(model.speed_tier, 0)
        return min(1.0, max(0.0, base))
    
    def invoke_model(self, model_name: str, prompt: str,
                     context_length: Optional[int] = None,
                     temperature: float = 0.3,
                     timeout: Optional[int] = None) -> Dict:
        start=time.monotonic()
        try:
            invoke,_,_=_native_generation()
            if self.ollama_host.rstrip('/') not in ('http://localhost:11434','http://127.0.0.1:11434'):raise ValueError('LOCAL_PROVIDER_ROUTE_NOT_BOUND')
            result,context=invoke({'model':model_name,'prompt':prompt,'options':{'temperature':temperature},'stream':False},'/api/generate',context_length,timeout)
            return {'success':True,'response':result.get('response',''),'model':model_name,'eval_count':result.get('eval_count',0),'eval_duration':result.get('eval_duration',0),'wall_time':time.monotonic()-start,'context':context}
        except Exception as e:
            return {'success':False,'error':str(e),'wall_time':time.monotonic()-start}

class SpartanLocalInference:
    """Spartan's unified local inference interface"""
    
    def __init__(self, ollama_host: str = "http://localhost:11434"):
        self.registry = LocalInferenceRegistry(ollama_host)
        self.registry.discover_models()
        self.registry.get_loaded_models()
        self.invocation_log: List[Dict] = []
    
    def reason(self, proposition: str, faculty: str = None, 
               required_caps: List[str] = None, prefer_speed: bool = True) -> Dict:
        """Invoke local inference for reasoning task"""
        
        model = self.registry.select_model(
            task=proposition,
            required_caps=required_caps or ['reasoning'],
            prefer_speed=prefer_speed
        )
        
        if not model:
            return {"success": False, "error": "No suitable model available"}
        
        prompt = self._construct_prompt(proposition, faculty)
        result = self.registry.invoke_model(model.name, prompt)
        
        self.invocation_log.append({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "proposition": proposition,
            "faculty": faculty,
            "model": model.name,
            "success": result.get('success'),
            "response_length": len(result.get('response', '')),
            "wall_time": result.get('wall_time', 0)
        })
        
        return result
    
    def _construct_prompt(self, proposition: str, faculty: str = None) -> str:
        base = "You are Spartan, the unified intelligence of Fabrica Ultima on The_Launchpad (Windows). "
        if faculty:
            base += f"Operating through {faculty} faculty. "
        base += f"Proposition: {proposition}\nReasoning:"
        return base
    
    def challenge(self, reasoning: str, challenger: str = "Cyclops") -> Dict:
        """Invoke cross-model challenge"""
        prompt = f"As {challenger}, challenge:\n\n{reasoning}\n\nCounterarguments:"
        model = self.registry.select_model(
            task="challenge",
            required_caps=['reasoning', 'analysis'],
            prefer_loaded=False,
            prefer_speed=False  # Use best model for challenge
        )
        if model:
            return self.registry.invoke_model(model.name, prompt)
        return {"success": False, "error": "No challenge model available"}

    def get_status(self) -> Dict:
        """Get inference system status"""
        return {
            "models_available": len(self.registry.models),
            "models_loaded": self.registry.loaded_models,
            "invocations": len(self.invocation_log),
            "last_invocation": self.invocation_log[-1] if self.invocation_log else None
        }

import time
import urllib.request
from datetime import datetime, timezone
from typing import Dict, List, Optional
from dataclasses import dataclass

if __name__ == "__main__":
    print("=== SPARTAN LOCAL INFERENCE TEST ===")
    spartan = SpartanLocalInference()
    print(f"Models: {len(spartan.registry.models)}")
    print(f"Loaded: {spartan.registry.loaded_models}")
    
    # Quick reasoning test
    result = spartan.reason("What is Spartan?", faculty="Anima", required_caps=['quick_reasoning'], prefer_speed=True)
    print(f"Quick reasoning: {result.get('success')} - {result.get('response', '')[:100]}")
    
    # Challenge test
    if result.get('success'):
        challenge = spartan.challenge(result['response'], "Cyclops")
        print(f"Challenge: {challenge.get('success')} - {challenge.get('response', '')[:100]}")
    
    print(f"Status: {spartan.get_status()}")
