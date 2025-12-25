import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

def clean_numeric(val):
    """Helper to clean financial strings like '1,234.50' or '17.5'"""
    if isinstance(val, str):
        val = val.replace("'", "").replace(",", "").strip()
    try:
        return float(val)
    except:
        return np.nan

class IndexBasedVariance:
    """Calculates variance metrics using VIX Term Structure Indices (1D to 1Y)."""
    def __init__(self, csv_path):
        df = pd.read_csv(csv_path)
        df['Last'] = df['Last'].apply(clean_numeric)
        
        # Mapping known index names to their day horizons
        day_map = {
            'VIX1D': 1, 'VIX9D': 9, 'VIX INDEX': 30,
            'VIX3M': 91, 'VIX6M': 182, 'VIX1Y': 365
        }
        
        data = []
        for name, days in day_map.items():
            mask = df['Financial Instrument'].str.contains(name, case=False, na=False)
            if mask.any():
                val = df.loc[mask, 'Last'].values[0]
                data.append({'Days': days, 'Spot_Vol': val})
        
        self.raw_df = pd.DataFrame(data).sort_values('Days')
        self.results = self._calculate()

    def _calculate(self):
        results = []
        days = self.raw_df['Days'].values
        vols = self.raw_df['Spot_Vol'].values
        
        for i in range(len(days)):
            t2, sig2 = days[i], vols[i]
            total_var = t2 * (sig2**2)
            t1 = 0 if i == 0 else days[i-1]
            sig1 = 0 if i == 0 else vols[i-1]
            
            # Gap Energy = Energy(T2) - Energy(T1)
            gap = total_var - (t1 * sig1**2)
            fwd_var = gap / (t2 - t1)
            
            results.append({
                'Start_Day': t1, 'End_Day': t2,
                'Fwd_Vol': np.sqrt(max(0, fwd_var)),
                'Fwd_Var': fwd_var, 'Var_Gap': gap,
                'Total_Var': total_var
            })
        return pd.DataFrame(results)

class FuturesBasedVariance:
    """Calculates variance metrics using VIX Futures and the Spot VIX anchor."""
    def __init__(self, csv_path):
        df = pd.read_csv(csv_path)
        df['Last'] = df['Last'].apply(clean_numeric)
        
        # Spot VIX anchor
        spot_mask = df['Financial Instrument'].str.contains('VIX INDEX', na=False)
        self.spot_vix = df.loc[spot_mask, 'Last'].values[0]
        
        # Filter for rows that are actually futures (have Days to Last Trading Day)
        futs = df.dropna(subset=['Days to Last Trading Day']).sort_values('Days to Last Trading Day')
        self.fut_prices = futs['Last'].tolist()
        self.fut_days = futs['Days to Last Trading Day'].tolist()
        self.results = self._calculate()

    def _calculate(self):
        results = []
        cum_var = 0
        t1 = 0
        
        # Interval 1: 0 to first expiry uses Spot VIX
        # Subsequent intervals use the preceding Future price as the forward rate
        rates = [self.spot_vix] + self.fut_prices
        end_points = self.fut_days # These are the expiration days
        
        for i in range(len(end_points)):
            t2 = end_points[i]
            fwd_vol = rates[i]
            fwd_var = fwd_vol**2
            gap = fwd_var * (t2 - t1)
            cum_var += gap
            
            results.append({
                'Start_Day': t1, 'End_Day': t2,
                'Fwd_Vol': fwd_vol, 'Fwd_Var': fwd_var,
                'Var_Gap': gap, 'Total_Var': cum_var
            })
            t1 = t2
            
        return pd.DataFrame(results)

def plot_all(idx_obj, fut_obj):
    """Generates a 4-panel analysis including the Volatility Basis."""
    fig, axes = plt.subplots(4, 1, figsize=(12, 18), sharex=True)
    
    # Grid covers the union of both time horizons
    max_days = int(max(idx_obj.results['End_Day'].max(), fut_obj.results['End_Day'].max()))
    grid = np.linspace(1, max_days, max_days)
    
    def get_values(df, col, grid_days, is_step=True):
        vals = []
        for d in grid_days:
            # Find the row where d falls inside [Start, End]
            match = df[(df['Start_Day'] < d) & (df['End_Day'] >= d)]
            if not match.empty:
                vals.append(match.iloc[0][col])
            elif d > df['End_Day'].max():
                # FIX: Use the last known value if out of bounds
                vals.append(df.iloc[-1][col])
            else:
                vals.append(df.iloc[0][col])
        return np.array(vals)

    # 1. Total Variance
    # We use linear interpolation for total variance as it is an accumulation
    idx_total = np.interp(grid, [0] + idx_obj.results['End_Day'].tolist(), [0] + idx_obj.results['Total_Var'].tolist())
    fut_total = np.interp(grid, [0] + fut_obj.results['End_Day'].tolist(), [0] + fut_obj.results['Total_Var'].tolist())
    axes[0].plot(grid, idx_total, label='Index-Based', color='blue', lw=2)
    axes[0].plot(grid, fut_total, label='Futures-Based', color='red', ls='--', lw=2)
    axes[0].set_title('Total Variance Accumulation ($T \cdot \sigma^2$)', fontsize=14)
    axes[0].set_ylabel('Total Variance Units')

    # 2. Forward Variance
    idx_fvar = get_values(idx_obj.results, 'Fwd_Var', grid)
    fut_fvar = get_values(fut_obj.results, 'Fwd_Var', grid)
    axes[1].plot(grid, idx_fvar, label='Index Fwd Var', color='blue')
    axes[1].plot(grid, fut_fvar, label='Futures Fwd Var', color='red', ls='--')
    axes[1].set_title('Forward Variance Rate ($\sigma_{fwd}^2$)', fontsize=14)
    axes[1].set_ylabel('Variance Rate')

    # 3. Forward Volatility
    idx_fvol = get_values(idx_obj.results, 'Fwd_Vol', grid)
    fut_fvol = get_values(fut_obj.results, 'Fwd_Vol', grid)
    axes[2].plot(grid, idx_fvol, label='Index Fwd Vol', color='blue')
    axes[2].plot(grid, fut_fvol, label='Futures Fwd Vol', color='red', ls='--')
    axes[2].set_title('Forward Volatility ($\sigma_{fwd}$)', fontsize=14)
    axes[2].set_ylabel('Volatility (%)')

    # 4. Volatility Basis
    basis = idx_fvol - fut_fvol
    axes[3].fill_between(grid, basis, 0, where=(basis >= 0), color='green', alpha=0.3, label='Index > Futures')
    axes[3].fill_between(grid, basis, 0, where=(basis < 0), color='orange', alpha=0.3, label='Futures > Index')
    axes[3].plot(grid, basis, color='black', lw=1, alpha=0.5)
    axes[3].axhline(0, color='black', lw=1)
    axes[3].set_title('Volatility Basis (Index Forward - Futures Forward)', fontsize=14)
    axes[3].set_ylabel('Diff (%)')
    axes[3].set_xlabel('Days from Dec 24, 2025')

    for ax in axes:
        ax.legend()
        ax.grid(True, alpha=0.2)
    
    plt.tight_layout()
    plt.savefig('variance_analysis_report.png')
    print("Report saved as 'variance_analysis_report.png'")

# Example Run (Using the uploaded files)
idx_model = IndexBasedVariance('1d_1y.csv')
fut_model = FuturesBasedVariance('vx_futures.csv')
plot_all(idx_model, fut_model)