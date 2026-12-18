import copy
import pandas as pd
import re
import ast
import os
import glob
import numpy as np
from scipy import stats
from matplotlib import pyplot as plt
import seaborn as sns
import matplot2tikz

def normalise_cons_time_series(sets):
    normalised = {}
    for key, df in sets.items():
        ## This only works when you know the max and min value of EVERY SINGLE CONS!!!
        # Normalise all data for consensus between 0-1
        for column in df.columns:
            if 'VA__' in column:
                min_val = -1
                max_val = 1
            else:
                min_val = 0
                max_val = 1
            if column != 'p':
                df[column]= (df[column] - min_val) / (max_val - min_val)
        normalised[key] = copy.deepcopy(df)
    return normalised

def normalise_agents_time_series(sets):
    normalised = []
    for df in sets:
        ## This only works when you know the max and min value of EVERY SINGLE CONS!!!
        # Normalise all data for consensus between 0-1
        #df = df.astype(float)
        for column in df.columns:
            if 'VA__' in column:
                min_val = -1
                max_val = 1
            else:
                min_val = 0
                max_val = 1
            if column != 'p':
                df[column]= (df[column] - min_val) / (max_val - min_val)
        normalised.append(copy.deepcopy(df))
    return normalised

## CREDIT: https://nedbatchelder.com/blog/200712/human_sorting
def tryint(s):
    try:
        return int(s)
    except:
        return s
def alphanum_key(s):
    """ Turn a string into a list of string and number chunks.
        "z23a" -> ["z", 23, "a"]
    """
    return [ tryint(c) for c in re.split('([0-9]+)', s) ]
def sort_nicely(l):
    """ Sort the given list in the way that humans expect.
    """
    l.sort(key=alphanum_key)
    return l

def parse_vector_cell(cell):
    """Parse a vector stored in a CSV cell.
    New synthetic consensus files store cons_pref/cons_act in a single
    cell, as a stringified Python-style list.
    """
    if isinstance(cell, list):
        return cell
    if pd.isna(cell):
        return []
    if isinstance(cell, str):
        # Remove the whitespace between the "[" and the first character, then the regex will match.
        # Otherwise, you end up with the string "[    mydecimalnumberhere" becoming [,mydecimalnumberhere], which is a syntax error
        cell = cell.strip('[]')
        return ast.literal_eval(','.join(re.sub(r'(?<=\S)(\s+)(?=-?\S)', ',', cell).splitlines()))
    return list(cell)

def preprocess_for_significance_testing(metric_rows, method_names, n_steps):
    # Define the lists of each method. Each method list will have name: {step1: [gini1, gini2, gini3], step2: [gini1, gini2, gini3], ...}
    method_lists = {}
    ## Construct a basic empty dict
    for method in method_names:
        method_lists[method] = {step: [] for step in range(n_steps)}

    ## Now fill out that template
    if metric_rows[0].get('gini_index') is None:
        residual_key = (
            "average_residual"
            if "average_residual" in metric_rows[0]
            else "residual"
        )
        for row in metric_rows:
            method = row['method']
            step = row['step']
            residual = row[residual_key]
            method_lists[method][step].append(residual)
            output_tag = "residual"
    else:
        for row in metric_rows:
            method = row['method']
            step = row['step']
            gini = row['gini_index']
            method_lists[method][step].append(gini)
            output_tag = "gini"
    return method_lists, output_tag


def _bonferroni_significance_level(n_tests, alpha=0.05):
    """Return a valid Bonferroni-corrected significance level."""
    if not isinstance(n_tests, (int, np.integer)) or n_tests < 1:
        raise ValueError("n_tests must be a positive integer")
    if not np.isfinite(alpha) or not 0 < alpha <= 1:
        raise ValueError("alpha must be a finite value between 0 and 1")
    return alpha / n_tests


def _is_significant(pvalue, significance_level):
    """Return whether a p-value is valid and below the significance level."""
    if pvalue is None or significance_level is None or pvalue == "nan" or significance_level == "nan":
        return False
    pvalue = float(pvalue)
    return bool(
        np.isfinite(pvalue)
        and 0 <= pvalue <= 1
        and pvalue < significance_level
    )

def rank_based_regression(metric_rows, method_names, n_steps, output_dir):
    """
    Perform a rank based regression analysis on the results to see if there is a significant difference between methods over all societies
    
    INPUTS:
        - A gini rows list.
    OUTPUTS:
        - A set of regression models that shows a relationship for the method over all society types (the "steps"). A winner is one that is significantly 
        better than the others, 
        and a loser is one that is significantly worse than the others. If a method is neither, then it is not significantly different from the others.
    """
    # Define the lists of each method. Each method list will have name: {step1: [gini1, gini2, gini3], step2: [gini1, gini2, gini3], ...}
    method_lists, output_tag = preprocess_for_significance_testing(metric_rows, method_names, n_steps)

    regressions = {}

    ## For each method, find the rank-based regression model over all steps. This will give us a single model for each method,
    # which we can then compare to see if there is a significant difference between methods.
    for method, steps in method_lists.items():
        # Given there are ~10 steps and ~500 data points per step
        x, y = [], []
        for step, metric_list in steps.items():
            x.extend([step] * len(metric_list))
            y.extend(metric_list)
        rx = stats.rankdata(x)
        ry = stats.rankdata(y)
        res = stats.linregress(rx, ry)
        t_stat = res.slope / res.stderr
        regressions[method] = {'slope': res.slope, 'intercept': res.intercept, 'pvalue': res.pvalue, 't_stat': t_stat}

    bonferroni_significance_level = _bonferroni_significance_level(len(method_lists))
    print(f"Regression Bonferroni significance level: {bonferroni_significance_level}")
    ## Add cols i regressions for significance testing, where we compare the p-value to the Bonferroni corrected alpha.
    for method, res in regressions.items():
        res['significant_bonferroni'] = _is_significant(res['pvalue'], bonferroni_significance_level)
        res['significant_alpha'] = _is_significant(res['pvalue'], 0.05)

    ## Save for a paper trail
    os.makedirs(output_dir, exist_ok=True)
    regressions_df = pd.DataFrame(regressions).transpose()
    regressions_df = regressions_df.astype({'slope': float, 'intercept': float, 'pvalue': float, 't_stat': float})
    regressions_df = regressions_df.round(2)
    regressions_df.to_csv(
        os.path.join(output_dir, f"rank_based_regression_{output_tag}_results.csv"),
        index=True,
        float_format="%.2f",
    )
    regressions_df.to_latex(
        os.path.join(output_dir, f"rank_based_regression_{output_tag}_results.tex"),
        index=True,
        float_format="%.2f",
    )
    return regressions

def friedman(metric_rows, method_names, n_steps, output_dir):
    """
    Perform the Friedman test on the results to see if there is a significant difference between methods.
    
    INPUTS:
        - A list of all "steps" considered, where each step has a list of every observation for each method.
    
    OUTPUT:
        - A single value that is the p-value of the Friedman test. If this value is less than alpha (after correcting with Bonferroni), we can reject the null hypothesis that there is no difference between methods.

    INPUTS:
        - metric_rows: A list of dictionaries, each containing the metrics for a single observation.
        - method_names: A list of the names of the methods being compared.
        - n_steps: The number of steps in the experiment.
        - output_dir: The directory where the output files will be saved.

    dir_dict is a dictionary of the form {experiment_id: (consensus_by_step, agents_by_step)}, where consensus_by_step is a dictionary of the form {method: pd.DataFrame} and agents_by_step 
        is a list of pd.DataFrame, one for each timestep.
    output_dir is the directory where the output files will be saved.
    """
    method_lists, output_tag = preprocess_for_significance_testing(metric_rows, method_names, n_steps)

    # Perform the Friedman test on each step.
    friedmans = {}
    for step in range(n_steps):
        step_data = [method_lists[method][step] for method in method_names]
        if len(step_data) > 1:
            stat, p_value = stats.friedmanchisquare(*step_data)
            friedmans[step] = {'pvalue': p_value, 't_stat': stat}
        else:
            friedmans[step] = {'pvalue': None, 't_stat': None}

    n_friedman_tests = sum(row['pvalue'] is not None for row in friedmans.values())
    bonferroni_significance_level = (
        _bonferroni_significance_level(n_friedman_tests)
        if n_friedman_tests
        else None
    )
    print("Friedman Bonferroni significance level: ", bonferroni_significance_level)

    for method, row in friedmans.items():
        row['significant_bonferroni'] = _is_significant(row['pvalue'], bonferroni_significance_level)
        row['significant_alpha'] = _is_significant(row['pvalue'], 0.05)

    ## Save to a csv for paper trail
    os.makedirs(output_dir, exist_ok=True)
    friedmans_df = pd.DataFrame(friedmans).transpose()
    friedmans_df = friedmans_df.astype({'pvalue': float, 't_stat': float}).round(2)
    # now we have transposed to convert the cols to float, transpose again to return it back to normal
    friedmans_df = friedmans_df.transpose()
    friedmans_df.to_csv(
        os.path.join(output_dir, f"friedman_test_{output_tag}_results.csv"),
        index=True,
        float_format="%.2f",
    )
    friedmans_df.to_latex(
        os.path.join(output_dir, f"friedman_test_{output_tag}_results.tex"),
        index=True,
        float_format="%.2f",
    )
    return friedmans

def wilcoxon(metric_rows, method_names, n_steps, output_dir, xticks, xlabel):
    """
    Perform the Wilcoxon signed-rank test on the results to see if there is a significant difference between methods.
    
    Wilcoxon is performed on every single pair of methods at every single step and stored.
    INPUTS:
        - A list of all "steps" considered, where each step has a list of every observation for each method.
    
    OUTPUT:
        - A single value that is the p-value of the Wilcoxon test. If this value is less than alpha (after correcting with Bonferroni), we can reject the null hypothesis that there is no difference between methods.
    """
    method_lists, output_tag = preprocess_for_significance_testing(metric_rows, method_names, n_steps)

    wilcoxons = {}
    for step in range(n_steps):
        step_data = {method: method_lists[method][step] for method in method_names}
        wilcoxons[step] = {}
        for i, method1 in enumerate(method_names):
            for j, method2 in enumerate(method_names):
                if i < j:
                    stat, p_value = stats.wilcoxon(step_data[method1], step_data[method2])
                    if p_value == "nan":
                        p_value = np.nan
                    differences = np.asarray(step_data[method1]) - np.asarray(step_data[method2])
                    differences = differences[differences != 0]
                    ranks = stats.rankdata(np.abs(differences))
                    r_plus = ranks[differences > 0].sum()
                    r_minus = ranks[differences < 0].sum()
                    if r_plus + r_minus == 0:
                        effect_size = 0.0
                    else:
                        effect_size = (r_plus - r_minus) / (r_plus + r_minus)
                    # Find the paired mean residual diff
                    mean_diff = np.mean(np.asarray(step_data[method1]) - np.asarray(step_data[method2]))
                    wilcoxons[step][f"({method1}, {method2})"] = {'pvalue': p_value, 't_stat': stat, 'effect_size': effect_size, 'mean_diff': mean_diff}
    # find bonferroni
    n_method_pairs = len(method_names) * (len(method_names) - 1) // 2
    n_wilcoxon_tests = n_method_pairs * n_steps
    bonferroni_significance_level = (
        _bonferroni_significance_level(n_wilcoxon_tests)
        if n_wilcoxon_tests
        else None
    )
    print("Wilcoxon Bonferroni significance level: ", bonferroni_significance_level)
    for step in wilcoxons.keys():
        for method, row in wilcoxons[step].items():
            row['significant_bonferroni'] = _is_significant(row['pvalue'], bonferroni_significance_level)
            row['significant_alpha'] = _is_significant(row['pvalue'], 0.05)

    ## Save to a csv for paper trail
    os.makedirs(output_dir, exist_ok=True)
    pd.DataFrame(wilcoxons).to_csv(os.path.join(output_dir, f"wilcoxon_test_{output_tag}_results.csv"), index=True) 

    ## Alternative presentation: heatmap, but X axis = steps (all steps), Y axis = method pairs (T vs SLM, T vs HCVA, etc.), and the value is the p-value. This will allow us to see which methods are significantly different from each other across all steps.
    # Create a new dataframe with method pairs as rows and steps as columns
    ## Exclude the irrelevant method and create one heatmap across all steps.
    method_names = [method for method in method_names]
    method_pairs = [
        f"({method1}, {method2})"
        for i, method1 in enumerate(method_names)
        for method2 in method_names[i + 1:]
    ]
    # Create a df that lists the p-values for each method pair at each step, and then plot a heatmap of the p-values.
    df = pd.DataFrame(index=method_pairs, columns=list(wilcoxons.keys()), dtype=float)
    for step, step_results in wilcoxons.items():
        for pair in method_pairs:
            df.loc[pair, step] = float(step_results[pair]['pvalue'])

    df.index = df.index.str.replace("SLM", "Salas Molina et al.", regex=False)
    df.index = df.index.str.replace("HCVA++", "PVA", regex=False)
    df.index = df.index.str.replace("1", "Utilitarian", regex=False)
    df.index = df.index.str.replace("inf", "Egalitarian", regex=False)
    df.index = df.index.str.replace("T", "Transition Point", regex=False)
    heatmap_significance_level = bonferroni_significance_level or 0.05
    color_values = df.ge(heatmap_significance_level).astype(float).where(df.notna())
    print("Wilcoxon p-values: ", df)

    # Keep the existing significance heatmap annotations and prepare mean differences
    # for the second heatmap.
    effect_size_df = pd.DataFrame(index=method_pairs, columns=list(wilcoxons.keys()), dtype=float)
    mean_diff_df = pd.DataFrame(index=method_pairs, columns=list(wilcoxons.keys()), dtype=float)
    for step, step_results in wilcoxons.items():
        for pair in method_pairs:
            effect_size_df.loc[pair, step] = step_results[pair]['effect_size'].round(2)
            mean_diff_df.loc[pair, step] = step_results[pair]['mean_diff'].round(2)

    ## PLOT 1, SIGNIFICANCE
    # Create a matplotlib fig to put this in
    fig, ax = plt.subplots(figsize=(10, 4), nrows=1, ncols=2, tight_layout=True)
    effect_map = sns.heatmap(
        color_values, annot=effect_size_df, fmt='.3g', cmap=sns.color_palette(["#55A868","#C44E52",], as_cmap=True),
        vmin=0, vmax=1, cbar=False, xticklabels=xticks, yticklabels=df.index, ax=ax[0]
    ).get_figure()
    ax[0].set_xticklabels(ax[0].get_xticklabels(), rotation=45, horizontalalignment='right')
    ax[0].set_yticklabels(ax[0].get_yticklabels(), rotation=0, horizontalalignment='right')
    ax[0].set_title("Significance and Effect Size")
    ax[0].set_xlabel(xlabel)
    ax[0].set_ylabel("Method Pair")
    ## PLOT 2, MEAN DIFFERENCE
    n_columns = mean_diff_df.shape[1]
    plot_xticks = xticks if len(xticks) == n_columns else list(mean_diff_df.columns)
    mean_diff_map = sns.heatmap(
        mean_diff_df, annot=True, fmt='.3g', cmap='vlag', center=0,
        xticklabels=plot_xticks, yticklabels=False, ax=ax[1]
    ).get_figure()
    ax[1].set_xticklabels(ax[1].get_xticklabels(), rotation=45, horizontalalignment='right')
    ax[1].set_title("Mean Difference")
    ax[1].set_xlabel(xlabel)
    ax[1].set_ylabel("")
    ## Save it
    tikz_path = os.path.join(output_dir, f"wilcoxon_test_{output_tag}_heatmaps.tex")
    try:
        matplot2tikz.save(tikz_path)
    except ValueError:
        plt.savefig(tikz_path.replace('.tex', '.pgf'))
    return wilcoxons


def _compute_gini(values):
    values = np.asarray(values, dtype=float).ravel()
    values = values[np.isfinite(values)]
    if values.size == 0:
        return 0.0
    mean = values.mean()
    if np.isclose(mean, 0.0):
        return 0.0
    return float(np.abs(np.subtract.outer(values, values)).mean() / (2.0 * mean))


def plot_averages(dir_dict, output_dir, xticklabels, xlabel, ylabel, font_size, output_filename, top_y=0.5, loc_pos="best", *, metric="residual", yticks=None,):
    """Plot per-agent residuals or per-experiment Gini indices by timestep."""
    from matplotlib.patches import Patch

    if metric not in ("residual", "gini"):
        raise ValueError("metric must be 'residual' or 'gini'")

    experiment_ids = list(dir_dict)
    if not experiment_ids:
        raise ValueError("dir_dict contains no experiments")

    n_experiments = len(experiment_ids)
    n_steps = len(dir_dict[experiment_ids[0]][1])
    method_names = list(dir_dict[experiment_ids[0]][0])

    if metric == "residual":
        n_agents = dir_dict[experiment_ids[0]][1][0].shape[0]
        if n_agents != 30:
            raise ValueError("Expected 30 source agents for every experiment and step")

    method_results = {}
    for method in method_names:
        if metric == "gini":
            values = np.empty((n_experiments, n_steps), dtype=float)
        else:
            values = np.empty((n_experiments, n_steps, n_agents), dtype=float)

        for experiment_index, experiment_id in enumerate(experiment_ids):
            consensus_by_step, agents_by_step = dir_dict[experiment_id]
            for timestep_id, agents_df in enumerate(agents_by_step):
                if method not in consensus_by_step:
                    raise ValueError(f"Missing {method} data for experiment {experiment_id}")

                params = [
                    column for column in agents_df.columns
                    if column in consensus_by_step[method].columns
                ]
                params.remove("Egalitarian")
                residuals = np.abs(
                    agents_df[params].to_numpy(dtype=float)
                    - consensus_by_step[method].iloc[timestep_id][params].to_numpy(dtype=float)
                ).sum(axis=1)

                if metric == "gini":
                    values[experiment_index, timestep_id] = _compute_gini(residuals)
                else:
                    values[experiment_index, timestep_id] = residuals

        average_by_step = (
            values.T if metric == "gini" else values.mean(axis=0)
        )
        method_results[method] = {
            "values": values,
            "average_by_step": average_by_step,
        }

    if metric == "gini":
        result_rows = [
            {
                "experiment": experiment_id,
                "method": method,
                "step": step,
                "gini_index": float(result["values"][experiment_index, step]),
            }
            for method, result in method_results.items()
            for experiment_index, experiment_id in enumerate(experiment_ids)
            for step in range(n_steps)
        ]
        results_filename = "gini_index.csv"
    else:
        result_rows = [
            {
                "method": method,
                "step": step,
                "agent": agent_id,
                "average_residual": float(average_residual),
            }
            for method, result in method_results.items()
            for step in range(n_steps)
            for agent_id, average_residual in enumerate(result["average_by_step"][step])
        ]
        results_filename = "per_agent_average_residuals.csv"

    os.makedirs(output_dir, exist_ok=True)
    pd.DataFrame(result_rows).to_csv(
        os.path.join(output_dir, results_filename), index=False
    )

    significance_output_dir = os.path.join(output_dir, "average_significance/")

    rank_based_regression(result_rows, method_names, n_steps, significance_output_dir)
    friedman(result_rows, method_names, n_steps, significance_output_dir)
    wilcoxon(result_rows, method_names, n_steps, significance_output_dir, xticks=xticklabels, xlabel=xlabel)

    figure, axis = plt.subplots(figsize=(20, 10))
    if metric == "gini":
        axis.set_ylim(0, top_y)
        axis.set_yticks(np.linspace(0, top_y, 11))
    elif yticks is not None:
        axis.set_ylim(yticks[0], yticks[-1])
        axis.set_yticks(yticks)

    method_count = len(method_results)
    offsets = np.linspace(-0.3, 0.3, method_count) if method_count > 1 else np.array([0.0])
    method_colours = plt.get_cmap("tab10").colors
    legend_handles = []
    for method_id, (method, result) in enumerate(method_results.items()):
        positions = np.arange(1, n_steps + 1, dtype=float) + offsets[method_id]
        distributions = [
            result["average_by_step"][step] for step in range(n_steps)
        ]
        violin_parts = axis.violinplot(
            distributions,
            positions=positions,
            showmeans=True,
            showmedians=True,
            showextrema=True,
            points=30,
        )
        colour = method_colours[method_id % len(method_colours)]
        for body in violin_parts["bodies"]:
            body.set_facecolor(colour)
            body.set_edgecolor(colour)
            body.set_alpha(0.45)
        for part_name in ("cmeans", "cmedians", "cbars", "cmins", "cmaxes"):
            if part_name in violin_parts:
                violin_parts[part_name].set_color(colour)
        label = "PVA" if method == "HCVA++" else method
        legend_handles.append(
            Patch(facecolor=colour, edgecolor=colour, alpha=0.45, label=label)
        )

    axis.set_xticks(range(1, n_steps + 1))
    axis.set_xticklabels(xticklabels, rotation=45, ha="right")
    axis.set_xlabel(xlabel)
    axis.set_ylabel("Gini index" if metric == "gini" and not ylabel else ylabel)
    axis.legend(handles=legend_handles, loc=loc_pos)
    axis.grid(True, axis="y", alpha=0.3)
    figure.tight_layout()

    full_output_path = os.path.join(output_dir, output_filename)
    if metric == "gini":
        figure.savefig(full_output_path, bbox_inches="tight")
    matplot2tikz.clean_figure()
    matplot2tikz.save(full_output_path.replace(".png", ".tex"))
    if metric == "gini":
        plt.show()
    return figure, axis

def plot_individual_residuals(dir_dict, output_dir, xticklabels, xlabel, ylabel, font_size, output_filename, top_y=0.5, loc_pos="best", *, yticks=None ):
    """Plot and report each agent's residual by society, method, and timestep."""
    from matplotlib.patches import Patch

    experiment_ids = list(dir_dict)
    if not experiment_ids:
        raise ValueError("dir_dict contains no experiments")

    n_experiments = len(experiment_ids)
    n_steps = len(dir_dict[experiment_ids[0]][1])
    method_names = list(dir_dict[experiment_ids[0]][0])

    n_agents = dir_dict[experiment_ids[0]][1][0].shape[0]
    if n_agents != 30:
        raise ValueError("Expected 30 source agents for every experiment and step")

    method_results = {}
    for method in method_names:
        values = np.empty((n_experiments, n_steps, n_agents), dtype=float)

        for experiment_index, experiment_id in enumerate(experiment_ids):
            consensus_by_step, agents_by_step = dir_dict[experiment_id]
            for timestep_id, agents_df in enumerate(agents_by_step):
                if method not in consensus_by_step:
                    raise ValueError(f"Missing {method} data for experiment {experiment_id}")

                params = [
                    column for column in agents_df.columns
                    if column in consensus_by_step[method].columns
                ]
                params.remove("Egalitarian")
                residuals = np.abs(
                    agents_df[params].to_numpy(dtype=float)
                    - consensus_by_step[method].iloc[timestep_id][params].to_numpy(dtype=float)
                ).sum(axis=1)

                values[experiment_index, timestep_id] = residuals

        method_results[method] = {
            "values": values,
        }

    result_rows = [
        {
            "experiment": experiment_id,
            "method": method,
            "step": step,
            "agent": agent_id,
            "residual": float(residual),
        }
        for method, result in method_results.items()
        for experiment_index, experiment_id in enumerate(experiment_ids)
        for step in range(n_steps)
        for agent_id, residual in enumerate(result["values"][experiment_index, step])
    ]
    results_filename = "per_agent_individual_residuals.csv"

    os.makedirs(output_dir, exist_ok=True)
    pd.DataFrame(result_rows).to_csv(
        os.path.join(output_dir, results_filename), index=False
    )

    significance_output_dir = os.path.join(output_dir, "individual_significance/")

    rank_based_regression(result_rows, method_names, n_steps, significance_output_dir)
    friedman(result_rows, method_names, n_steps, significance_output_dir)
    wilcoxon(result_rows, method_names, n_steps, significance_output_dir, xticks=xticklabels, xlabel=xlabel)

    figure, axis = plt.subplots(figsize=(20, 10))
    if yticks is not None:
        axis.set_ylim(yticks[0], yticks[-1])
        axis.set_yticks(yticks)

    method_count = len(method_results)
    offsets = np.linspace(-0.3, 0.3, method_count) if method_count > 1 else np.array([0.0])
    method_colours = plt.get_cmap("tab10").colors
    legend_handles = []
    for method_id, (method, result) in enumerate(method_results.items()):
        positions = np.arange(1, n_steps + 1, dtype=float) + offsets[method_id]
        distributions = [
            result["values"][:, step, :].ravel() for step in range(n_steps)
        ]
        violin_parts = axis.violinplot(
            distributions,
            positions=positions,
            showmeans=True,
            showmedians=True,
            showextrema=True,
            points=30,
        )
        colour = method_colours[method_id % len(method_colours)]
        for body in violin_parts["bodies"]:
            body.set_facecolor(colour)
            body.set_edgecolor(colour)
            body.set_alpha(0.45)
        for part_name in ("cmeans", "cmedians", "cbars", "cmins", "cmaxes"):
            if part_name in violin_parts:
                violin_parts[part_name].set_color(colour)
        label = "PVA" if method == "HCVA++" else method
        legend_handles.append(
            Patch(facecolor=colour, edgecolor=colour, alpha=0.45, label=label)
        )

    axis.set_xticks(range(1, n_steps + 1))
    axis.set_xticklabels(xticklabels, rotation=45, ha="right")
    axis.set_xlabel(xlabel)
    axis.set_ylabel(ylabel)
    axis.legend(handles=legend_handles, loc=loc_pos)
    axis.grid(True, axis="y", alpha=0.3)
    figure.tight_layout()

    full_output_path = os.path.join(output_dir, output_filename)
    matplot2tikz.clean_figure()
    matplot2tikz.save(full_output_path.replace(".png", ".tex"))
    return figure, axis

def plot_synth(agents_pvs_dir, agents_prip_dir, cons_dir, steps, experiment_name):
    """
    This method computes from synthetic data
    """

    ## Step 1: Get a list of all output directories, and prune if any runs (a single folder within cons_dir) is missing a "step" (a society)
    # Find output_dirs/sum
    all_cons_files = os.listdir(cons_dir)
    cons_files_by_dir = {}
    list_of_output_dirs = []
    for fname in all_cons_files:
        match = re.search(r"DIR_([0-9]+)_RUN_([0-9]+)", fname)
        if not match:
            continue
        dir_id = match.group(1)
        # Now add the file anyway, even if it isn't an end of line.
        cons_files_by_dir.setdefault(dir_id, [])
        cons_files_by_dir[dir_id].append(os.path.join(cons_dir, fname))

    # Sort: (Note, these are filenames for cons sets)
    for temp_dir_list in cons_files_by_dir.values():
        temp_dir_list = sort_nicely(
            temp_dir_list)  # This says unused, but debug mode shows that it is being sorted, so is being treated as a pointer.

    # Remove all runs that failed to complete (i.e. don't have the right number of timesteps)
    temp_dict = copy.deepcopy(cons_files_by_dir)
    for key, temp_dir_list in temp_dict.items():
        if len(temp_dir_list) != int(steps) + 1 :
            del cons_files_by_dir[key]

    list_of_output_dirs = list(cons_files_by_dir.keys())

    ## Step 2: For every dir we have (and a dir is a single full run of the experiment i.e. cons_dir/0/, cons_dir/1/, etc.), we want to 
    # load all the consensus and agents data (cons_dir/number/RUN_foo_STEP_bar.csv) into a dict of dfs, and normalise them.
    # Construct dir_dict of form {dir_id: [normalised_cons, normalised_agents], ...}
    
    # for every dir
    dir_dict = {}
    for dir in list_of_output_dirs:
        ## We don't need this:
        #if not os.path.exists(dir):
        #    os.mkdir(dir)
        agents_list = []
        # input every single agent, place in a list of df (form: [t1_agents, t2_agents, etc.). dir = some int correspodning to cons_dir/**dir**
        # This ag_pvs and ag_prip are going to return a list len(steps) for the entire dir experiment.
        ag_pvs = glob.glob(agents_pvs_dir + str(dir) + "/" + "*PVS*")
        ag_prip = glob.glob(agents_prip_dir + str(dir) + "/" + "*PriP*")
        sorted_ag_pvs = sort_nicely(ag_pvs)
        sorted_ag_prip = sort_nicely(ag_prip)

        # Use the agents header col to name cons_pref and cons_act.
        # These should be stable for all timesteps in the same dir.
        agents_pvs_header_df = pd.read_csv(sorted_ag_pvs[0], nrows=0)
        pref_cols = [col for col in agents_pvs_header_df.columns if 'P__' in col]
        act_cols = [col for col in agents_pvs_header_df.columns if 'VA__' in col]

        # Read in those agents whose dirs we preprocessed 
        for i in range(0, len(sorted_ag_pvs)):
            agents_pvs_df = pd.read_csv(sorted_ag_pvs[i])
            agents_prip_df = pd.read_csv(sorted_ag_prip[i], usecols=["Egalitarian"])
            agents_df = pd.concat([agents_pvs_df, agents_prip_df], axis=1, join="inner")
            agents_list.append(agents_df)
        

        # For each cons found, load into a df, store in a dict of dfs with baseline names.
        #   Manually define names as runner.py does not set them
        # cons_files_by_dir[dir] is a list of all cons files by this dir.
        cons_run_files = sort_nicely(cons_files_by_dir[dir])
        cons_sets_parts = {}
        for run_index, cons_file in enumerate(cons_run_files):
            source_files = [cons_file]
            # This should always be 1.
            for source_file in source_files:
                cons_run_df = pd.read_csv(source_file)
                # for every row, where row wil be a single consensus (for a method)
                for _, row in cons_run_df.iterrows():
                    key = str(row["NAME"])
                    # Make a dataframe after unpacking the values from cons_pref and cons_act, append the Egalitarian pref.
                    cons_df = pd.DataFrame(
                        [[*row[pref_cols], *row[act_cols], row["consensus_preference"]]],
                        columns=pref_cols + act_cols + ["Egalitarian"],
                    )
                    cons_sets_parts.setdefault(key, []).append(cons_df)
        
        # Now we have all of that, we can make cons_sets that is of type dict, with key = method name, 
        # value = df of all consensus for that method (across all runs)
        # So cons_sets will allow us to ask for all possible consensuses for a method, where each row is a single run of that method 
        # e.g. cons_sets["HCVA"] will be a df of all HCVA consensuses across all runs, where runs = cons_dir/0/ <all csvs here>
        cons_sets = {
            key: pd.concat(parts, ignore_index=True)
            for key, parts in cons_sets_parts.items()
        }

        ## Step 3: Normalise the cons and agents dataframes, and remove the symmetric cols (P__A__B == P__B__A) 

        # remove the irrelevant cols from every single df you've just sorted out. Create a list of params to use with residuals
        #  Every df will have the same cols, so we find them for one, and copy this
        # note, we will use values_list and actions_list to filter our data analysis plots-synthetic.
        values_list = pref_cols
        cleaned_values_list = values_list.copy()
        # Clean list_of_params
        # Remove all cols that have the same two values (P__Universalism__Universalism, P__Benevolence__Benevolence, etc.)
        for col in values_list:
            col_split = col.split("__")
            if len(col_split) == 3 and col_split[1] == col_split[2]:
                cleaned_values_list.remove(col)
            elif col in cleaned_values_list:
                # Not dropped, so drop the symmetrical col (P__A__B == P__B__A)
                symmetrical_col = "P__" + col_split[2] + "__" + col_split[1]
                if symmetrical_col in cleaned_values_list:
                    cleaned_values_list.remove(symmetrical_col)

        ## Again, because every method will have the exact same col names, we just use HCVA here.
        actions_list = act_cols
        agents_cols_to_keep = cleaned_values_list + actions_list + ["Egalitarian"]
        cons_cols_to_keep = cleaned_values_list + actions_list + ["Egalitarian"]

        # Filter using cols_to_keeps (Agents list and cons list will be the same)
        for i in range(0, len(agents_list)):
            agents_list[i] = agents_list[i][agents_cols_to_keep]
        cons_sets = {k: v[cons_cols_to_keep] for k, v in cons_sets.items()}

        normalised_cons_sets = normalise_cons_time_series(cons_sets)
        normalised_agents_df = normalise_agents_time_series(agents_list)
        dir_dict[int(dir)] = [normalised_cons_sets, normalised_agents_df]
    return dir_dict