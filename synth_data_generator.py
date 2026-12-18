import numpy as np
from PIL.ImageOps import scale
from scipy.stats import truncnorm
from datetime import datetime as dt
import csv
import random
import copy
from datetime import date
from lp_regression.solve import *
import os

from collections import defaultdict

## SEED USED IN ALL EXP.
#seed = 4832095623890
#rng = np.random.default_rng(seed)

## SEED USED IN COMPLEXITY EXP.
seed = 6738910547833
rng = np.random.default_rng(seed)


def generate_prips_groupings(agent_ids, n_values, sigma_prip, p_group_factor):
    prips = {}
    agent_ps = defaultdict(lambda: np.empty(shape=(1, n_values)))
    # Assign agents to groups
    group_a = rng.choice(a=np.arange(len(agent_ids)), size=int((len(agent_ids) * p_group_factor)), replace=False)
    # Find strengths for each agent, considering their group and the values that group holds.
    for agent in agent_ids:
        a_trunc = 0
        b_trunc = 1
        loc = 1 if agent in group_a else 0
        a, b = (a_trunc - loc) / sigma_prip, (b_trunc - loc) / sigma_prip
        prip = truncnorm.rvs(a, b, loc=loc, scale=sigma_prip, size=1, random_state=rng)
        np.clip(prip, 0, 1, out=prip)
        prips[agent] = prip[0]
    return prips

def generate_prips(agent_ids, ps, vas, pvs_filename, n_values, n_actions, sigma_prip, maximise):
    """Generates a PriP set for agents by considering the PVS and alignment."""
    P_list, J_list, w, country_dict = FormalisationObjects(filename=pvs_filename, delimiter=',', weights=0,
                                                           n_values=n_values, n_actions=n_actions)
    ## INF
    _, _, cons_pref_inf = aggregate_inf(P_list, J_list, w, np.inf, True)
    _, _, cons_act_inf = aggregate_inf(P_list, J_list, w, np.inf, False)
    cons_act_inf = cons_act_inf[:len(cons_act_inf) // 2]
    ## 1
    _, _, cons_pref_1 = aggregate_one(P_list, J_list, w, 1, True)
    _, _, cons_act_1 = aggregate_one(P_list, J_list, w, 1, False)
    cons_act_1 = cons_act_1[:len(cons_act_1) // 2]
    # For each agent, find their residual to the egalitarian (inf) and utilitarian (1) consensus.
    # Maximising strategy: assign the PrIP whose consensus is closest to the agent's own preferences.
    #    If not maximising, always be utilitarian
    # If the egalitarian consensus is closer (inf_diff < ones_diff), centre PrIP on 1 (high egalitarian).
    # If the utilitarian consensus is closer, centre PrIP on 0.
    prips = {}
    for agent in agent_ids:
        vas_flat = vas[agent].T.flatten()  # transpose to value-major order to match consensus ordering
        inf_diff = np.abs(cons_pref_inf - ps[agent].flatten()).sum() + np.abs(cons_act_inf - vas_flat).sum()
        ones_diff = np.abs(cons_pref_1 - ps[agent].flatten()).sum() + np.abs(cons_act_1 - vas_flat).sum()
        a_trunc = 0
        b_trunc = 1
        if maximise:
            if inf_diff < ones_diff and maximise:
                # if we want egal to be closer to 1
                # loc and scale are just mean and std for normal.
                # We start with mu = p, scale = 0.08.
                #   To truncate this, you have to normalise this. truncnorm expects the trunc points to be stds away from the mean, rather than points on the x-axis
                loc = 1
                a, b = (a_trunc - loc) / sigma_prip, (b_trunc - loc) / sigma_prip
                prip = truncnorm.rvs(a, b, loc=loc, scale=sigma_prip, size=1, random_state=rng)
            else:
                # Find some value close to 0 (utilitarian) that is truncated to be between 0 and 1.
                loc = 0
                a, b = (a_trunc - loc) / sigma_prip, (b_trunc - loc) / sigma_prip
                prip = truncnorm.rvs(a, b, loc=loc, scale=sigma_prip, size=1, random_state=rng)
        else:
            ## If we are minimising, we want the exact same logic, but reversed. If the egalitarian consensus is closer, we want to be utilitarian (0). If the utilitarian consensus is closer, we want to be egalitarian (1).
            if inf_diff < ones_diff:
                # if we want egal to be closer to 1, but we are minimising, we put loc as 0
                # loc and scale are just mean and std for normal.
                # We start with mu = p, scale = 0.08.
                #   To truncate this, you have to normalise this. truncnorm expects the trunc points to be stds away from the mean, rather than points on the x-axis
                loc = 0
                a, b = (a_trunc - loc) / sigma_prip, (b_trunc - loc) / sigma_prip
                prip = truncnorm.rvs(a, b, loc=loc, scale=sigma_prip, size=1, random_state=rng)
            else:
                # opposite again.
                loc = 1
                a, b = (a_trunc - loc) / sigma_prip, (b_trunc - loc) / sigma_prip
                prip = truncnorm.rvs(a, b, loc=loc, scale=sigma_prip, size=1, random_state=rng)
        np.clip(prip, 0, 1, out=prip)
        prips[agent] = prip[0]
    return prips

def generate_random_prips(agent_ids):
        """Generates a PriP set for agents by considering the PVS and alignment."""
        prips = {}
        for agent in agent_ids:
            prips[agent] = rng.random()
        return prips

def generate_ps(agent_ids, n_values, mu=0.75, p_group_factor=0.5, sigma=0.05):
    agent_ps = defaultdict(lambda: np.empty(shape=(1,n_values)))
    # Assign values to groups
    values_list = [i for i in range(n_values)]
    num_of_vals = rng.integers(1, len(values_list))
    strong_vals_group_a = rng.choice(values_list, size=int(num_of_vals), replace=False)
    # Assign agents to groups
    group_a = rng.choice(a=np.arange(len(agent_ids)), size=int((len(agent_ids)*p_group_factor)), replace=False)
    # Find strengths for each agent, considering their group and the values that group holds.
    for agent in agent_ids:
        if agent in group_a:
            samples_a= rng.normal(mu, sigma, len(strong_vals_group_a))
            samples_b = rng.normal(1-mu, sigma, len(values_list)-len(strong_vals_group_a))
        else:
            samples_a = rng.normal(1-mu, sigma, len(strong_vals_group_a))
            samples_b = rng.normal(mu, sigma, len(values_list)-len(strong_vals_group_a))
        # Save these samples in the right order
        for k in range(0, n_values):
            if k in strong_vals_group_a:
                # pop
                last, samples_a = samples_a[-1], samples_a[:-1]
                agent_ps[agent][0][k] = copy.deepcopy(last)
            else:
                last, samples_b = samples_b[-1], samples_b[:-1]
                agent_ps[agent][0][k] = copy.deepcopy(last)
    # get these values to be preferences
    for agent, agent_values in agent_ps.items():
        # for every value in the values list, compare it to every other value
        diff = agent_values[0][:, np.newaxis] - agent_values
        if np.max(diff) - np.min(diff) == 0:
            diff_norm = np.full(diff.shape, 0.5)
        else:
            diff_norm = (diff- np.min(diff)) / (np.max(diff) - np.min(diff))
        np.clip(diff_norm, 0, 1, out=diff_norm)
        agent_ps[agent] = copy.deepcopy(diff_norm)
    return agent_ps, group_a, strong_vals_group_a

def generate_vas(agent_ids, n_values, n_actions, va_mu, sigma=0.05, group_a=(), strong_a=(), coupling=0.0):
    # Set the id for the group and which values are strong by grabbing the values in the list.
    values = np.arange(n_values)
    group_a = set(int(a) for a in group_a)
    strong_a = set(int(v) for v in strong_a)

    # Add defaults 
    h = {0: np.array([1.0 if v in strong_a else -1.0 for v in values]),
         1: np.array([-1.0 if v in strong_a else 1.0 for v in values])}
    
    agent_vas = {agent: np.empty((0, n_values)) for agent in agent_ids}
    # For every action in actions
    for _ in range(n_actions):
        # Find which values the action promotes
        promoted = rng.choice(values, size=int(rng.integers(1, n_values)), replace=False)
        # for each value, if it is promoted by the action, assign it positive, else, negative
        shared = np.where(np.isin(values, promoted), 1.0, -1.0)
        # dictate if the group supports the action or not.
        stance = {0: rng.choice([-1.0, 1.0]), 1: rng.choice([-1.0, 1.0])}
        for agent in agent_ids:
            # For every agent, get their group, grp 0 is a, grp 1 is b
            g = 0 if agent in group_a else 1
            # motivated just checks if the agent agrees with the group they're in
            motivated = rng.random() < coupling
            # The direction is what the action generally is, mutiplied by the groups actions
            # if the agent doesnt agree with the group, it thinks shared, and so it goes by default.
            direction = stance[g] * h[g] if motivated else shared
            va = np.clip(rng.normal(va_mu * direction, sigma), -1, 1)
            agent_vas[agent] = np.vstack([agent_vas[agent], va])
    return agent_vas

def generate_random_ps(agent_ids, n_values):
    agent_ps = {}
    for agent in agent_ids:
        agent_ps[agent] = rng.random(n_values)
        # for every value in the values list, compare it to every other value
        diff = agent_ps[agent][:, np.newaxis] - agent_ps[agent]
        if np.max(diff) - np.min(diff) == 0:
            diff_norm = np.full(diff.shape, 0.5)
        else:
            diff_norm = (diff - np.min(diff)) / (np.max(diff) - np.min(diff))
        np.clip(diff_norm, 0, 1, out=diff_norm)
        agent_ps[agent] = copy.deepcopy(diff_norm)
    return agent_ps

def generate_random_vas(agent_ids, n_values,n_actions):
    """Generates action judgements for certain actions and preferences, returns as a dict of agents/vas"""
    # Assign actions to values
    agent_vas = defaultdict(lambda: np.empty(shape=(0,n_values)))

    for action in range(0, n_actions):
        for agent in agent_ids:
            va = rng.random(size=n_values)
            va = (2*va)-1
            np.clip(va, -1, 1, out=va)
            agent_vas[agent] = np.append(agent_vas[agent], [copy.deepcopy(va)], axis=0)
    return agent_vas

def save_pvs(ps, vas, agents_ids, n_values, n_acts, filename, output_dir):
    # Values + Preferences + Action Judgements
    now = str(date.today())
    values_fn = now + "_"+filename + "_PVS.csv"
    print("The output output_dir is: ", output_dir, " and the filename is: ", values_fn, "")
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
        print("Created directory: " + output_dir)
    else:
        print("Directory already exists: " + output_dir)
    with open(output_dir+values_fn, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        # Header
        header = ["country"]
        # P__vi__vj columns
        for vi in range(n_values):
            for vj in range(n_values):
                header.append(f"P__{vi}__{vj}")
        # VA__v__a columns
        for v in range(n_values):
            for a in range(n_acts):
                header.append(f"VA__{v}__{a}")
        writer.writerow(header)
        # Rows
        for agent in agents_ids:
            ## Is there something fishy with these two lines?
            P = np.array(ps[agent], dtype=float)
            VA = np.array(vas[agent], dtype=float)
            row = [agent]
            for i in range(n_values):
                for j in range(n_values):
                    row.append(float(P[i, j]))
            # Ensure n_values and n_acts are being used the same when writing columns. Value first is how plots-synthetic-ESS data is constructed, so we copy this.
            for i in range(n_values):
                for k in range(n_acts):
                    # Generate vas generates vas action major, although we want to store it value major.
                    row.append(float(VA[k, i]))
            writer.writerow(row)
    return output_dir+values_fn

def save_prips(prips, agents_ids, filename, output_dir):
    now = str(date.today())
    principles_fn = now+"_"+filename+"_PriP.csv"
    print("The output output_dir is: ", output_dir, " and the filename is: ", filename, "")
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
        print("Created directory: " + output_dir)
    else:
        print("Directory already exists: " + output_dir)
    with open(output_dir+principles_fn, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        # Header
        header = ["country", "Egalitarian"]
        writer.writerow(header)
        # Rows
        for country in agents_ids:
            PriP = prips[country]
            row = [country, PriP]
            writer.writerow(row)
    return

def generate(n_values, n_actions, n_agents, sigma_prip=0.3,p_group_factor=0.5,
             mu_p=0.75, va_mu=0.75, sigma_p=0.05, sigma_va=0.05, maximise=True, pvs_filename="default", prip_filename="default", pvs_output_dir="", prip_output_dir="", prip_groups=False, prip_group_factor=0.5, va_coupling=0.5):
    """Generates a synthetic data distribution.
    - n_values: number of values
    - n_actions: number of actions
    - n_agents: number of agents
    - sigma_prip: The sigma value for PriP generation.
    - mu_p: The mean of the normal dist. for p vals
    - sigma_p: The std of the normal dist. for p vals
    - p_group_factor: The percentage of agents assigned to a group.
    """
    agent_ids = list(range(n_agents))

    ## Step 1: Sample from a normal distribution to find the strength of values for every agent - Generating P strength.
    # Then, convert these strengths to pairwise preferences
    ps, group_a, strong_a = generate_ps(agent_ids, n_values, mu_p, p_group_factor, sigma_p)
    ## Step 1.2: Given the number of actions and values, randomly assign an action 1 or more values it promotes.
    # The remaining values are demoted. This can always be random.
    vas = generate_vas(agent_ids, n_values, n_actions, va_mu, sigma_va, group_a, strong_a, va_coupling)
    ## Step 1.3 Given the ps and vas, save the pvs to a csv.
    pvs_dir = save_pvs(ps, vas, agent_ids, n_values, n_actions, pvs_filename, pvs_output_dir)

    ## Step 3: For every agent's PVS, we can use the value aggregation code to find aggregations of 1 and inf. We find the consensus that minimises
    # the agent's residual. This consensus (when converted back to a preference) is the mean point of the normal distribution.
    if prip_groups:
        print("generating prip groupings.")
        prips = generate_prips_groupings(agent_ids, n_values, sigma_prip, prip_group_factor)
    else:
        prips = generate_prips(agent_ids, ps, vas, pvs_dir, n_values, n_actions, sigma_prip, maximise)
    ## Step 3.1: Save prips to a csv.
    save_prips(prips, agent_ids, prip_filename, prip_output_dir)
    return ps, vas, prips, agent_ids

def generate_randoms(n_values, n_actions, n_agents,  pvs_filename="default", prip_filename="default", pvs_output_dir="", prip_output_dir=""):
    agent_ids = list(range(n_agents))
    ps = generate_random_ps(agent_ids, n_values)
    vas = generate_random_vas(agent_ids, n_values,n_actions)
    pvs_dir = save_pvs(ps, vas, agent_ids, n_values, n_actions, pvs_filename, pvs_output_dir)
    prips = generate_random_prips(agent_ids)
    ## Step 3.1: Save prips to a csv.
    save_prips(prips, agent_ids, prip_filename, prip_output_dir)
    return ps, vas, prips, agent_ids

if __name__ == "__main__":
    output_dir = "value_systems/Synthetic/"
    for run in range(500):
        ### Initial: agents, values, actions
        #for ag in range(2, 30,1):
        #    generate(n_values=4, n_actions=2, n_agents=ag, sigma_prip=0.5, p_group_factor=0.5,
        #            mu_p=0.85, va_mu=0.85, maximise=True, pvs_filename="vary_agents_"+str(ag), prip_filename="vary_agents_"+str(ag), pvs_output_dir=output_dir+"vary_agents/PVS/"+str(run)+"/", prip_output_dir=output_dir+"vary_agents/PriP/"+str(run)+"/")
        #for val in range(2,10,1):
        #    generate(n_values=val, n_actions=2, n_agents=30, sigma_prip=0.5, p_group_factor=0.5,
        #            mu_p=0.85, va_mu=0.85, maximise=True, pvs_filename="vary_values_"+str(val), prip_filename="vary_values_"+str(val), pvs_output_dir=output_dir+"vary_vals/PVS/"+str(run)+"/", prip_output_dir=output_dir+"vary_vals/PriP/"+str(run)+"/")
        #for act in range(1, 10, 1):
        #    generate(n_values=4, n_actions=act, n_agents=30, sigma_prip=0.5, p_group_factor=0.5,
        #             mu_p=0.85, va_mu=0.85, maximise=True, pvs_filename="vary_actions_" + str(act), prip_filename="vary_actions_" + str(act), pvs_output_dir=output_dir+"vary_acts/PVS/"+str(run)+"/", prip_output_dir=output_dir+"vary_acts/PriP/"+str(run)+"/")
        
        
        ## MAJ/MIN SPLIT
        grp_facts = np.linspace(0.5, 1, 10)
        for grp_fact in grp_facts:
            generate(n_values=4, n_actions=2, n_agents=30, sigma_prip=0.5, p_group_factor=grp_fact,
                     mu_p=0.85, va_mu=0.85, maximise=True, pvs_filename="vary_grp_fact_"+str(grp_fact), prip_filename="vary_grp_fact_"+str(grp_fact), pvs_output_dir=output_dir+"vary_grp_fact/PVS/"+str(run)+"/", prip_output_dir=output_dir+"vary_grp_fact/PriP/"+str(run)+"/")

        ## EXTREME PVSs
        mupvamu = np.linspace(0.5, 1, 10)
        for mup_vamu in mupvamu:
            generate(n_values=4, n_actions=2, n_agents=30, sigma_prip=0.5, p_group_factor=0.7,
                     mu_p=mup_vamu, va_mu=mup_vamu, maximise=True, pvs_filename="vary_mup_vamu_"+str(mup_vamu), prip_filename="vary_mup_vamu_"+str(mup_vamu), pvs_output_dir=output_dir+"vary_mup_vamu/PVS/"+str(run)+"/", prip_output_dir=output_dir+"vary_mup_vamu/PriP/"+str(run)+"/")

        ## HOW MUCH DO ACTIONS MATTER
        for lam in np.linspace(0, 1, 10):
            generate(n_values=4, n_actions=2, n_agents=30, sigma_prip=0.5, p_group_factor=0.7,
                    mu_p=0.85, va_mu=0.85, va_coupling=lam, maximise=True,
                    pvs_filename="vary_va_coupling_"+str(lam), prip_filename="vary_va_coupling_"+str(lam),
                    pvs_output_dir=output_dir+"vary_va_coupling/PVS/"+str(run)+"/",
                    prip_output_dir=output_dir+"vary_va_coupling/PriP/"+str(run)+"/")

        ## PriP ALIGNMENT
        sigma_prips = np.linspace(0, 1, 10)
        sigma_prips = np.delete(sigma_prips, 0)
        for sigma_prip in sigma_prips:
            generate(n_values=4, n_actions=2, n_agents=30, sigma_prip=sigma_prip, p_group_factor=0.7,
                     mu_p=0.85, va_mu=0.85, maximise=True, pvs_filename="vary_sigma_prip_"+str(sigma_prip), prip_filename="vary_sigma_prip_"+str(sigma_prip), pvs_output_dir=output_dir+"vary_sigma_prip/PVS/"+str(run)+"/", prip_output_dir=output_dir+"vary_sigma_prip/PriP/"+str(run)+"/")
        
        ## What if every person is completely random?
        generate_randoms(n_values=4, n_actions=2, n_agents=30, pvs_filename="randoms", prip_filename="randoms", pvs_output_dir=output_dir+"randoms/PVS/"+str(run)+"/", prip_output_dir=output_dir+"randoms/PriP/"+str(run)+"/")
        ## What if every person minimised their PriP strategy?
        sigma_prips = np.linspace(0, 1, 10)
        sigma_prips = np.delete(sigma_prips, 0)
        for sigma_prip in sigma_prips:
            generate(n_values=4, n_actions=2, n_agents=30, sigma_prip=sigma_prip, p_group_factor=0.7,
                     mu_p=0.85, va_mu=0.85, maximise=False, pvs_filename="vary_sigma_prip_minimise_strategy"+str(sigma_prip), prip_filename="vary_sigma_prip_minimise_strategy"+str(sigma_prip), pvs_output_dir=output_dir+"vary_sigma_prip_minimise_strategy/PVS/"+str(run)+"/", prip_output_dir=output_dir+"vary_sigma_prip_minimise_strategy/PriP/"+str(run)+"/")

     
        ## What if there are varying sizes of groups A and B for $PriP$ selection, having no $PVS-PriP$ alignment with agents' $PVS$.
        prip_grp_facts = np.linspace(0, 1, 10)
        prip_grp_facts = np.delete(prip_grp_facts, 0)
        for prip_grp_fact in prip_grp_facts:
            generate(n_values=4, n_actions=2, n_agents=30, sigma_prip=0.5, p_group_factor=0.7,
                     mu_p=0.85, va_mu=0.85, maximise=False, pvs_filename="vary_prip_grp_fact"+str(prip_grp_fact), prip_filename="vary_prip_grp_fact"+str(prip_grp_fact), pvs_output_dir=output_dir+"vary_prip_grp_fact/PVS/"+str(run)+"/", prip_output_dir=output_dir+"vary_prip_grp_fact/PriP/"+str(run)+"/",
                     prip_groups=True, prip_group_factor=prip_grp_fact)

    ## Space and time complexity experiments
    ### Increase number of values/actions/agents - Can methods handle bigger matrices?
    for mult in [1, 2, 3, 4, 5]:
        generate(n_values=4*mult, n_actions=2*mult, n_agents=30*mult, sigma_prip=0.5, p_group_factor=0.7,
                    mu_p=0.85, va_mu=0.85, maximise=True, pvs_filename="vary_space_time_complexity_size"+str(mult), prip_filename="vary_space_time_complexity_size"+str(mult), pvs_output_dir=output_dir+"vary_space_time_complexity_size/PVS/"+str(1)+"/", prip_output_dir=output_dir+"vary_space_time_complexity_size/PriP/"+str(1)+"/")
    ### Increase the spread of values, actions, prips. - Can methods handle more extreme values?
    mus = [0.6, 0.7, 0.8, 0.9, 1]
    sigmas = [0.25, 0.2, 0.15, 0.1, 0.05]
    for mu, sigma in zip(mus, sigmas):
        generate(n_values=4, n_actions=2, n_agents=30, sigma_prip=sigma, p_group_factor=0.7,
                    mu_p=mu, va_mu=mu, sigma_p=sigma, sigma_va=sigma, maximise=True, pvs_filename="vary_space_time_complexity_extremes"+str(mu), prip_filename="vary_space_time_complexity_extremes"+str(mu), pvs_output_dir=output_dir+"vary_space_time_complexity_extremes/PVS/"+str(1)+"/", prip_output_dir=output_dir+"vary_space_time_complexity_extremes/PriP/"+str(1)+"/") 