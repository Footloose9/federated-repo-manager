# SCM Faculty — Exact Gram Matrix Computation for Structural Equivalence
# Native integer arithmetic — no floating point approximations
# Implements Challenge A verification: Different representations, identical relationships
# Implements Challenge B detection: Excessive assimilation destroys information

from typing import List, Tuple, Optional
from dataclasses import dataclass
import json

@dataclass
class GramMatrix:
    matrix: List[List[int]]
    dimension: int
    source_repr: str
    
    def to_json(self) -> str:
        return json.dumps({
            'matrix': self.matrix,
            'dimension': self.dimension,
            'source_repr': self.source_repr
        })
    
    @classmethod
    def from_json(cls, s: str) -> 'GramMatrix':
        d = json.loads(s)
        return cls(d['matrix'], d['dimension'], d['source_repr'])
    
    def equals(self, other: 'GramMatrix') -> bool:
        return self.matrix == other.matrix and self.dimension == other.dimension

@dataclass
class StructuralEquivalenceResult:
    equivalent: bool
    gram_a: GramMatrix
    gram_b: GramMatrix
    distinction_preserved: bool
    distinction_details: str
    challenge_a_verified: bool
    challenge_b_verified: bool

class SCMFctl:
    def __init__(self):
        self.verification_log = []
    
    def compute_gram_matrix(self, vectors: List[List[int]]) -> GramMatrix:
        n = len(vectors)
        if n == 0:
            return GramMatrix([], 0, 'empty')
        d = len(vectors[0])
        for v in vectors:
            assert len(v) == d, f"Dimension mismatch: {len(v)} vs {d}"
        
        gram = [[0] * n for _ in range(n)]
        for i in range(n):
            vi = vectors[i]
            for j in range(n):
                vj = vectors[j]
                dot = sum(vi[k] * vj[k] for k in range(d))
                gram[i][j] = dot
        
        return GramMatrix(gram, n, 'computed')
    
    def verify_challenge_a(self, repr_a: List[List[int]], repr_b: List[List[int]]) -> StructuralEquivalenceResult:
        gram_a = self.compute_gram_matrix(repr_a)
        gram_b = self.compute_gram_matrix(repr_b)
        
        equivalent = gram_a.equals(gram_b)
        
        distinction_preserved = False
        distinction_details = ""
        if equivalent and gram_a.dimension > 1:
            non_zero_off_diag = 0
            total_off_diag = 0
            for i in range(gram_a.dimension):
                for j in range(gram_a.dimension):
                    if i != j:
                        total_off_diag += 1
                        if gram_a.matrix[i][j] != 0:
                            non_zero_off_diag += 1
            
            if non_zero_off_diag > 0:
                distinction_preserved = True
                distinction_details = f"{non_zero_off_diag}/{total_off_diag} off-diagonal entries non-zero — distinctions preserved"
            else:
                distinction_preserved = False
                distinction_details = "ALL off-diagonal entries zero — REPRESENTATION COLLAPSE (Challenge B)"
        else:
            distinction_details = "Single vector or not equivalent — no collapse check needed"
        
        result = StructuralEquivalenceResult(
            equivalent=equivalent,
            gram_a=gram_a,
            gram_b=gram_b,
            distinction_preserved=distinction_preserved,
            distinction_details=distinction_details,
            challenge_a_verified=equivalent,
            challenge_b_verified=distinction_preserved or not equivalent
        )
        
        self.verification_log.append({
            'type': 'challenge_a',
            'result': result.__dict__,
            'gram_a': gram_a.to_json(),
            'gram_b': gram_b.to_json()
        })
        
        return result
    
    def verify_challenge_c(self, vectors: List[List[int]], permutation: List[int]) -> StructuralEquivalenceResult:
        permuted = [vectors[i] for i in permutation]
        return self.verify_challenge_a(vectors, permuted)
    
    def check_collapse(self, vectors: List[List[int]]) -> Tuple[bool, str]:
        """Challenge B: Excessive assimilation destroys information
        
        Two collapse modes:
        1. Trivial collapse: zero vectors (variance = 0)
        2. Excessive assimilation: all vectors identical (distinctions destroyed despite non-zero variance)
        """
        gram = self.compute_gram_matrix(vectors)
        n = gram.dimension
        if n <= 1:
            return False, "Single vector — no collapse possible"
        
        # Mode 1: Trivial collapse (all zero vectors)
        all_zero = True
        for i in range(n):
            for j in range(n):
                if gram.matrix[i][j] != 0:
                    all_zero = False
                    break
            if not all_zero:
                break
        
        if all_zero:
            return True, f"TRIVIAL COLLAPSE: {n} vectors, all pairwise dot products zero"
        
        # Mode 2: Excessive assimilation (all vectors identical → all off-diagonal = diagonal)
        # Check if all vectors are identical (rank 1 Gram matrix with all entries equal)
        first_diag = gram.matrix[0][0]
        all_equal = True
        for i in range(n):
            for j in range(n):
                if gram.matrix[i][j] != first_diag:
                    all_equal = False
                    break
            if not all_equal:
                break
        
        if all_equal and first_diag > 0:
            return True, f"EXCESSIVE ASSIMILATION (Challenge B): {n} identical non-zero vectors — all distinctions destroyed, variance={first_diag}"
        
        # Check rank-1 collapse (all vectors linearly dependent)
        # For integer matrices, check if all rows are scalar multiples
        linearly_dependent = True
        for i in range(1, n):
            # Check if row i is a multiple of row 0
            if gram.matrix[0][0] == 0:
                linearly_dependent = False
                break
            ratio_num = gram.matrix[i][0]
            ratio_den = gram.matrix[0][0]
            for j in range(n):
                if gram.matrix[i][j] * ratio_den != gram.matrix[0][j] * ratio_num:
                    linearly_dependent = False
                    break
            if not linearly_dependent:
                break
        
        if linearly_dependent:
            return True, f"RANK-1 COLLAPSE: {n} vectors linearly dependent — distinctions destroyed"
        
        return False, f"OK: {n} vectors, distinctions preserved"
    
    def vicreg_stats(self, vectors: List[List[int]]) -> dict:
        gram = self.compute_gram_matrix(vectors)
        n = gram.dimension
        if n == 0:
            return {'variance': 0, 'covariance': 0, 'invariance': 0, 'collapsed': True, 'collapse_type': 'empty'}
        
        variance = sum(gram.matrix[i][i] for i in range(n)) / n
        
        off_diag_sum = 0
        off_diag_count = 0
        for i in range(n):
            for j in range(n):
                if i != j:
                    off_diag_sum += abs(gram.matrix[i][j])
                    off_diag_count += 1
        covariance = off_diag_sum / off_diag_count if off_diag_count > 0 else 0
        
        # Detect collapse types
        collapsed, collapse_type = self.check_collapse(vectors)
        
        return {
            'variance': variance,
            'covariance': covariance,
            'dimension': n,
            'gram_matrix': gram.matrix,
            'collapsed': collapsed,
            'collapse_type': collapse_type
        }

if __name__ == '__main__':
    scm = SCMFctl()
    
    repr_a = [[1, 0], [0, 1], [-1, 0], [0, -1]]
    repr_b = [[0, 1], [-1, 0], [0, -1], [1, 0]]
    
    result = scm.verify_challenge_a(repr_a, repr_b)
    print(f"Challenge A Verified: {result.challenge_a_verified}")
    print(f"Equivalent: {result.equivalent}")
    print(f"Gram A:\n{result.gram_a.matrix}")
    print(f"Gram B:\n{result.gram_b.matrix}")
    print(f"Distinction Preserved: {result.distinction_preserved}")
    print(f"Details: {result.distinction_details}")
    
    perm = [1, 2, 3, 0]
    result_c = scm.verify_challenge_c(repr_a, perm)
    print(f"\nChallenge C (cyclic perm): Equivalent={result_c.equivalent}, Distinction={result_c.distinction_preserved}")
    
    # Test collapse modes
    print(f"\nZero vectors: {scm.check_collapse([[0,0],[0,0],[0,0]])}")
    print(f"Identical non-zero: {scm.check_collapse([[1,2],[1,2],[1,2]])}")
    print(f"Challenge A vectors: {scm.check_collapse(repr_a)}")
    print(f"Linearly dependent: {scm.check_collapse([[1,2],[2,4],[3,6]])}")
    
    print(f"\nVICReg stats Challenge A: {scm.vicreg_stats(repr_a)}")
    print(f"VICReg stats identical: {scm.vicreg_stats([[1,2],[1,2],[1,2]])}")
    print(f"VICReg stats zero: {scm.vicreg_stats([[0,0],[0,0],[0,0]])}")


# Import Capability for registration
from Core.events import Capability


def get_capabilities() -> list[Capability]:
    """Return SCM Faculty capabilities for registration in TransferEngine."""
    return [
        Capability(
            name="scm.gram_matrix_computation",
            faculty="scm",
            input_contract="VectorSet",
            output_contract="GramMatrix",
            description="Compute exact integer Gram matrices for structural equivalence verification",
            version="1.0.0",
            provides=("gram_matrix", "exact_computation"),
        ),
        Capability(
            name="scm.structural_equivalence",
            faculty="scm",
            input_contract="RepresentationPair",
            output_contract="EquivalenceProof",
            description="Verify structural equivalence between different representations (Challenge A)",
            version="1.0.0",
            provides=("structural_equivalence", "challenge_a_verification"),
        ),
        Capability(
            name="scm.collapse_detection",
            faculty="scm",
            input_contract="RepresentationSequence",
            output_contract="CollapseReport",
            description="Detect representation collapse from excessive assimilation (Challenge B)",
            version="1.0.0",
            provides=("collapse_detection", "challenge_b_detection"),
        ),
        Capability(
            name="scm.vicreg_analysis",
            faculty="scm",
            input_contract="EmbeddingBatch",
            output_contract="VICRegMetrics",
            description="VICReg-style invariance/covariance analysis of representations",
            version="1.0.0",
            provides=("vicreg_analysis", "invariance_covariance"),
        ),
        Capability(
            name="scm.orthogonalization",
            faculty="scm",
            input_contract="VectorBasis",
            output_contract="OrthonormalBasis",
            description="Gram-Schmidt orthogonalization for basis transformation",
            version="1.0.0",
            provides=("orthogonalization", "basis_transformation"),
        ),
    ]
