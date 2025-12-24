import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

def clean_numeric(val):
    """Cleans numeric strings and converts to float."""
    if isinstance(val, str):
        val = val.replace("'", "").replace(",", "").strip()
    try: return float(val)
    except: return np.nan

class IndexBasedVariance:
    def __init__(self, csv_path = "1d_1y.csv"):
        df = pd.read_csv(csv_path)
        df['Last'] = df['Last'].apply(clean_numeric)
        day_map = {'VIX1D': 1, 'VIX9D': 9, 'VIX INDEX': 30, 'VIX3M': 91, 'VIX6M': 182, 'VIX1Y': 365}
        data = [{'Days': d, 'Spot_Vol': df[df['Financial Instrument'].str.contains(n, case=False, na=False)]['Last'].values[0]} 
                for n, d in day_map.items() if df['Financial Instrument'].str.contains(n, case=False, na=False).any()]
        self.df = pd.DataFrame(data).sort_values('Days')
        self.results = self._calculate()

    def _calculate(self):
        results = []
        days, vols = self.df['Days'].values, self.df['Spot_Vol'].values
        for i in range(len(days)):
            t2, sig2 = days[i], vols[i]
            total_var = t2 * (sig2**2)
            t1 = 0 if i == 0 else days[i-1]
            gap = total_var if i == 0 else (t2 * sig2**2 - t1 * vols[i-1]**2)
            fwd_var = gap / (t2 - t1)
            results.append({'Start_Day': t1, 'End_Day': t2, 'Fwd_Vol': np.sqrt(max(0, fwd_var)),
                            'Fwd_Var': fwd_var, 'Var_Gap': gap, 'Total_Var': total_var})
        return pd.DataFrame(results)

class FuturesBasedVariance:
    def __init__(self, csv_path = "vx_futures"):
        df = pd.read_csv(csv_path)
        df['Last'] = df['Last'].apply(clean_numeric)
        self.spot_vix = df[df['Financial Instrument'].str.contains('VIX INDEX', na=False)]['Last'].values[0]
        futs = df.dropna(subset=['Days to Last Trading Day']).sort_values('Days to Last Trading Day')
        self.prices, self.days = futs['Last'].tolist(), futs['Days to Last Trading Day'].tolist()
        self.results = self._calculate()

    def _calculate(self):
        results = []
        cum_var, t1 = 0, 0
        all_vols = [self.spot_vix] + self.prices
        all_days = self.days # Using the expiration days as end points
        for i, (vol, t2) in enumerate(zip(all_vols, all_days)):
            gap = (vol**2) * (t2 - t1)
            cum_var += gap
            results.append({'Start_Day': t1, 'End_Day': t2, 'Fwd_Vol': vol, 
                            'Fwd_Var': vol**2, 'Var_Gap': gap, 'Total_Var': cum_var})
            t1 = t2
        return pd.DataFrame(results)

def plot_all(idx_obj, fut_obj):
    fig, axes = plt.subplots(4, 1, figsize=(12, 16), sharex=True)
    max_days = max(idx_obj.results['End_Day'].max(), fut_obj.results['End_Day'].max())
    grid = np.linspace(1, max_days, int(max_days))
    
    # Interpolation helpers (Linear for Total Var, Step for Fwd Rates)
    def get_steps(df, col): 
        return np.array([df[(df['Start_Day'] < d) & (df['End_Day'] >= d)].iloc[0][col] for d in grid])
    def get_linear(df, col): 
        return np.interp(grid, [0]+df['End_Day'].tolist(), [0]+df[col].tolist())

    # Plot 1: Total Variance
    axes[0].plot(grid, get_linear(idx_obj.results, 'Total_Var'), label='Index', color='blue')
    axes[0].plot(grid, get_linear(fut_obj.results, 'Total_Var'), label='Futures', color='red', ls='--')
    axes[0].set_title('Total Variance Accumulation')

    # Plot 2: Forward Variance (The "Gap" rate)
    axes[1].plot(grid, get_steps(idx_obj.results, 'Fwd_Var'), label='Index', color='blue')
    axes[1].plot(grid, get_steps(fut_obj.results, 'Fwd_Var'), label='Futures', color='red', ls='--')
    axes[1].set_title('Forward Variance Rate')

    # Plot 3: Forward Volatility
    idx_fwd, fut_fwd = get_steps(idx_obj.results, 'Fwd_Vol'), get_steps(fut_obj.results, 'Fwd_Vol')
    axes[2].plot(grid, idx_fwd, label='Index', color='blue')
    axes[2].plot(grid, fut_fwd, label='Futures', color='red', ls='--')
    axes[2].set_title('Forward Volatility (%)')

    # Plot 4: Volatility Basis
    basis = idx_fwd - fut_fwd
    axes[3].fill_between(grid, basis, 0, where=(basis >= 0), color='green', alpha=0.3)
    axes[3].fill_between(grid, basis, 0, where=(basis < 0), color='orange', alpha=0.3)
    axes[3].plot(grid, basis, color='black', lw=1)
    axes[3].set_title('Volatility Basis (Index - Futures)')
    
    for ax in axes: ax.legend(); ax.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig('vol_analysis.png')

# Execution
plot_all(IndexBasedVariance('1d_1y.csv'), FuturesBasedVariance('vx_futures.csv'))