# Mathematical Definitions Used in the Classes

### Total Variance
Total Variance ($T \cdot \sigma_{spot}^2$): The cumulative "uncertainty energy" at time $T$.

### Variance Gap
Variance Gap ($\Delta \text{Var}$): The amount of new variance energy added between two time points.

- For Index: $T_2 \sigma_2^2 - T_1 \sigma_1^2$
- For Futures: $\sigma_{fwd}^2 \cdot (T_2 - T_1)$

### Forward Variance
Forward Variance ($\sigma_{fwd}^2$): The "intensity" or rate of variance added per day during a specific window.

$$\sigma_{fwd}^2 = \frac{\Delta \text{Var}}{\Delta T}$$

### Volatility Basis
Volatility Basis: The difference between the Forward Volatility derived from SPX Options (Index) and that priced in VIX Futures.

$$\text{Basis} = \sigma_{fwd, \text{Index}} - \sigma_{fwd, \text{Futures}}$$
