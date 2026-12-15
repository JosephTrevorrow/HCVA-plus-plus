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
        for row in metric_rows:
            method = row['method']
            step = row['step']
            residual = row['average_residual']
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

    bonferroni_singnificance_level = 0.05/len(method_lists)
    print(f"Regression Bonferroni significance level: {bonferroni_singnificance_level}")
    ## Add cols i regressions for significance testing, where we compare the p-value to the Bonferroni corrected alpha.
    for method, res in regressions.items():
        res['significant_bonferroni'] = res['pvalue'] < bonferroni_singnificance_level
        res['significant_alpha'] = res['pvalue'] < 0.05 

    ## Save for a paper trail
    os.makedirs(output_dir, exist_ok=True)
    pd.DataFrame(regressions).to_csv(os.path.join(output_dir, f"rank_based_regression_{output_tag}_results.csv"), index=True)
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

    bonferroni_singnificance_level = 0.05 / n_steps
    print("Friedman Bonferroni significance level: ", bonferroni_singnificance_level)

    for method, row in friedmans.items():
        row['significant_bonferroni'] = row['pvalue'] < bonferroni_singnificance_level
        row['significant_alpha'] = row['pvalue'] < 0.05 

    ## Save to a csv for paper trail
    os.makedirs(output_dir, exist_ok=True)
    pd.DataFrame(friedmans).to_csv(os.path.join(output_dir, f"friedman_test_{output_tag}_results.csv"), index=True) 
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
                    ## Effect size follows Kerby (2014), r = T/S where T is t statistic and S is the total rank sum.
                    # Total rank sum is (n*n+1)/2 (all combinations of ranks, divided by 2 because we only want the positive ranks)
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
    n_method_pairs = len(method_names) * (len(method_names) - 1) / 2
    bonferroni_singnificance_level = 0.05/ (n_method_pairs+n_steps)
    print("Wilcoxon Bonferroni significance level: ", bonferroni_singnificance_level)
    for step in wilcoxons.keys():
        for method, row in wilcoxons[step].items():
            row['significant_bonferroni'] = row['pvalue'] < bonferroni_singnificance_level
            row['significant_alpha'] = row['pvalue'] < 0.05 

    ## Save to a csv for paper trail
    os.makedirs(output_dir, exist_ok=True)
    pd.DataFrame(wilcoxons).to_csv(os.path.join(output_dir, f"wilcoxon_test_{output_tag}_results.csv"), index=True) 

    ## Alternative presentation: heatmap, but X axis = steps (all steps), Y axis = method pairs (T vs SLM, T vs HCVA, etc.), and the value is the p-value. This will allow us to see which methods are significantly different from each other across all steps.
    # Create a new dataframe with method pairs as rows and steps as columns
    ## Exclude the irrelevant method and create one heatmap across all steps.
    method_names = [method for method in method_names if method != "SLM"]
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

    df.index = df.index.str.replace("SLM_REWEIGHTED", "Salas Molina et al.", regex=False)
    df.index = df.index.str.replace("HCVA++", "PVA", regex=False)
    df.index = df.index.str.replace("1", "Utilitarian", regex=False)
    df.index = df.index.str.replace("inf", "Egalitarian", regex=False)
    df.index = df.index.str.replace("T", "Transition Point", regex=False)
    color_values = df.ge(bonferroni_singnificance_level).astype(float).where(df.notna())
    print("Wilcoxon p-values: ", df)

    # Keep the existing significance heatmap annotations and prepare mean differences
    # for the second heatmap.
    effect_size_df = pd.DataFrame(index=method_pairs, columns=list(wilcoxons.keys()), dtype=float)
    mean_diff_df = pd.DataFrame(index=method_pairs, columns=list(wilcoxons.keys()), dtype=float)
    for step, step_results in wilcoxons.items():
        for pair in method_pairs:
            effect_size_df.loc[pair, step] = step_results[pair]['effect_size'].round(3)
            mean_diff_df.loc[pair, step] = step_results[pair]['mean_diff'].round(3)

    ## PLOT 1, SIGNIFICANCE
    # Create a matplotlib fig to put this in
    plt.figure(figsize=(max(16, len(wilcoxons) * 2.0), max(8, len(method_pairs) * 0.4)))
    seaborn_plot = sns.heatmap(
        color_values, annot=effect_size_df, fmt='.3g', cmap=sns.color_palette(["#55A868","#C44E52",], as_cmap=True),
        vmin=0, vmax=1, cbar=False, xticklabels=xticks, yticklabels=df.index
    )
    seaborn_plot.set_xticklabels(seaborn_plot.get_xticklabels(), rotation=45, horizontalalignment='right')
    seaborn_plot.set_yticklabels(seaborn_plot.get_yticklabels(), rotation=0, horizontalalignment='right')
    seaborn_plot.set_title("Significance and Effect Size")
    seaborn_plot.set_xlabel(xlabel)
    seaborn_plot.set_ylabel("Method Pair")
    ## Save it
    tikz_path = os.path.join(output_dir, f"wilcoxon_test_{output_tag}_sig_heatmap.tex")
    matplot2tikz.save(tikz_path)

    # Clear everything
    seaborn_plot = None 
    plt.clf() 

    ## PLOT 2, MEAN DIFFERENCE
    plt.figure(figsize=(max(16, len(wilcoxons) * 2.0), max(8, len(method_pairs) * 0.4)))
    n_columns = mean_diff_df.shape[1]
    plot_xticks = xticks if len(xticks) == n_columns else list(mean_diff_df.columns)
    mean_diff_plot = sns.heatmap(
        mean_diff_df, annot=True, fmt='.3g', cmap='vlag', center=0,
        xticklabels=plot_xticks, yticklabels=False,
    )
    mean_diff_plot.set_title("Mean Difference")
    mean_diff_plot.set_xlabel("")
    mean_diff_plot.set_ylabel("")
    ## Save it
    tikz_path = os.path.join(output_dir, f"wilcoxon_test_{output_tag}_mean_diff_heatmap.tex")
    try:
        matplot2tikz.save(tikz_path)
    except ValueError:
        # matplot2tikz cannot always export seaborn heatmaps. The error seems to be related to the colour palette.
        # Export the matrix directly as a small TikZ fallback.
        def tex_label(value):
            value = str(value)
            for char in ("\\", "_", "&", "%", "#", "$", "{", "}"):
                value = value.replace(char, "\\" + char)
            return value

        with open(tikz_path, "w", encoding="utf-8") as tex_file:
            tex_file.write("\\begin{tikzpicture}[font=\\small]\n")
            for row_idx, (pair, row) in enumerate(mean_diff_df.iterrows()):
                y = len(mean_diff_df) - row_idx - 1
                tex_file.write(f"\\node[anchor=east] at (-0.1,{y + 0.5}) {{{tex_label(pair)}}};\n")
                for col_idx, value in enumerate(row):
                    tex_file.write(
                        f"\\node[draw=gray,minimum width=0.65cm,minimum height=0.65cm] "
                        f"at ({col_idx + 0.5},{y + 0.5}) {{{tex_label(f'{value:.3g}' if pd.notna(value) else '')}}};\n"
                    )
            tex_file.write("\\end{tikzpicture}\n")

    return wilcoxons


def plot_synth(agents_pvs_dir, agents_prip_dir, cons_dir, steps, experiment_name, slm_reweighted_dir=None):
    """
    This method computes from synthetic data
    """

    ## Step 1: Get a list of all output directories, and prune if any runs (a single folder within cons_dir) is missing a "step" (a society)
    # Find output_dirs/sum
    all_cons_files = os.listdir(cons_dir)
    cons_files_by_dir = {}
    slm_files_by_dir = {}
    list_of_output_dirs = []
    for fname in all_cons_files:
        match = re.search(r"DIR_([0-9]+)_RUN_([0-9]+)", fname)
        if not match:
            continue
        dir_id = match.group(1)
        # Now add the file anyway, even if it isn't an end of line.
        cons_files_by_dir.setdefault(dir_id, [])
        cons_files_by_dir[dir_id].append(os.path.join(cons_dir, fname))

    if slm_reweighted_dir is not None:
        ## Add reweighted SLM if exists.
        if not os.path.isdir(slm_reweighted_dir):
            raise FileNotFoundError(f"SLM reweighted result directory not found: {slm_reweighted_dir}")
        for fname in os.listdir(slm_reweighted_dir):
            match = re.search(r"DIR_([0-9]+)_RUN_([0-9]+)", fname)
            if match:
                slm_files_by_dir.setdefault(match.group(1), []).append(os.path.join(slm_reweighted_dir, fname))

    # Sort: (Note, these are filenames for cons sets)
    for temp_dir_list in cons_files_by_dir.values():
        temp_dir_list = sort_nicely(
            temp_dir_list)  # This says unused, but debug mode shows that it is being sorted, so is being treated as a pointer.

    # Remove all runs that failed to complete (i.e. don't have the right number of timesteps)
    temp_dict = copy.deepcopy(cons_files_by_dir)
    for key, temp_dir_list in temp_dict.items():
        # Also look at the SLM reweighted files
        slm_files = slm_files_by_dir.get(key, [])
        if len(temp_dir_list) != int(steps) + 1 or (
                slm_reweighted_dir is not None and len(slm_files) != int(steps) + 1):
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
            if slm_reweighted_dir is not None:
                slm_file = sort_nicely(slm_files_by_dir[dir])[run_index]
                source_files.append(slm_file)

            # This will be >1 iff slm_reweighted exists.
            for source_file in source_files:
                cons_run_df = pd.read_csv(source_file)
                if source_file != cons_file:
                    ## so slm_reweighted...
                    cons_run_df = cons_run_df[cons_run_df["NAME"] == "SLM_REWEIGHTED"]
                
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