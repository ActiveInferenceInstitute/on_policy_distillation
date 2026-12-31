import Mathlib.Analysis.SpecialFunctions.Log.Basic
import Mathlib.Tactic.NormNum
import Mathlib.Tactic.Ring

/- The symmetric binary joint has two agreeing cells of mass p / 2 and
   two disagreeing cells of mass (1 - p) / 2. Both marginals are uniform. -/

noncomputable section
namespace OnPolicyDistillation.RealIdentity

def sigma (lam : ℝ) : ℝ := 1 / (1 + Real.exp (-lam))

def binaryEntropy (p : ℝ) : ℝ :=
  -(p * Real.log p) - (1 - p) * Real.log (1 - p)

/-- Contribution from two equal cells to KL(joint || product of marginals). -/
def pairKL (p : ℝ) : ℝ :=
  2 * ((p / 2) * Real.log ((p / 2) / (1 / 4)))

def mutualInformation (p : ℝ) : ℝ := pairKL p + pairKL (1 - p)

theorem sigma_bounds (lam : ℝ) : 0 < sigma lam ∧ sigma lam < 1 := by
  have h := Real.exp_pos (-lam)
  have hden : 0 < 1 + Real.exp (-lam) := add_pos zero_lt_one h
  unfold sigma
  refine ⟨div_pos zero_lt_one hden, (div_lt_iff₀ hden).mpr ?_⟩
  rw [one_mul]
  exact lt_add_of_pos_right _ h

theorem pairKL_eq (p : ℝ) (hp : 0 < p) :
    pairKL p = p * Real.log 2 + p * Real.log p := by
  unfold pairKL
  rw [show p / 2 / (1 / 4) = 2 * p by ring, Real.log_mul (by norm_num : (2 : ℝ) ≠ 0) hp.ne']
  ring

/-- Real-valued complement identity for every finite real coupling. -/
theorem mi_add_binaryEntropy (lam : ℝ) :
    mutualInformation (sigma lam) + binaryEntropy (sigma lam) = Real.log 2 := by
  obtain ⟨hp, hlt⟩ := sigma_bounds lam
  unfold mutualInformation binaryEntropy
  rw [pairKL_eq _ hp, pairKL_eq _ (sub_pos.mpr hlt)]
  ring

end OnPolicyDistillation.RealIdentity
end
