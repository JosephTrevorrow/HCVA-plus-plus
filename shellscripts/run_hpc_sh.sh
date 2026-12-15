#!/bin/bash

#SBATCH --job-name=ia23938-runner
#SBATCH --output=runner.out
#SBATCH --error=runner.err
#SBATCH --time=00:15:00
#SBATCH --mem=3G

sbatch HPC.sh
sbatch HPC_2.sh
sbatch HPC_3.sh
sbatch HPC_4.sh
sbatch HPC_5.sh
sbatch HPC_6.sh
sbatch HPC_7.sh

sbatch da.sh