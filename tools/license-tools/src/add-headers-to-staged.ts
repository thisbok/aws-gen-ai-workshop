/*
 * Copyright Amazon.com and its affiliates; all rights reserved.
 * SPDX-License-Identifier: LicenseRef-.amazon.com.-AmznSL-1.0
 * Licensed under the Amazon Software License  https://aws.amazon.com/asl/
 */

import { execSync } from "child_process";
import * as path from "path";
import { readLicenseConfig, LicenseType, isValidLicenseType } from "./utils";
import {
  createJsLicenseComment,
  createPyLicenseComment,
  prepareLicenseText,
  processJsLikeFile,
  processPythonFile,
  LICENSES,
} from "./add-headers";

interface StagedHeadersOptions {
  licenseType?: LicenseType;
  organization?: string;
  additionalNotice?: string;
  rootDir?: string;
}

interface StagedHeadersStats {
  added: number;
  updated: number;
  total: number;
  skipped: number;
}

/**
 * Get list of staged files that should be processed
 */
function getStagedFiles(): string[] {
  try {
    const gitCommand = "git diff --cached --name-only --diff-filter=ACMR";
    const result = execSync(gitCommand, { encoding: "utf-8" });

    // Get the repository root path
    const repoRoot = execSync("git rev-parse --show-toplevel", {
      encoding: "utf-8",
    }).trim();

    return (
      result
        .split("\n")
        .filter(Boolean)
        // Only include files in src or test directories
        // .filter(file => file.includes('/src/') || file.includes('/test/'))
        // Exclude generated files and node_modules
        .filter(
          (file) =>
            !file.includes("node_modules") &&
            !file.includes("site-packages") &&
            !file.includes("generated"),
        )
        // Convert relative paths to absolute paths
        .map((file) => path.resolve(repoRoot, file))
    );
  } catch (error) {
    console.error("Error getting staged files:", error);
    process.exit(1);
  }
}

/**
 * Process staged files and add/update license headers
 */
function processStageFiles(
  files: string[],
  options: StagedHeadersOptions,
  configPath?: string,
): StagedHeadersStats {
  // Read config file first
  const { config: fileConfig } = readLicenseConfig(configPath);

  // Merge file config with provided options
  const mergedOptions = {
    ...fileConfig,
    ...options,
    rootDir: options.rootDir || fileConfig.rootDir || process.cwd(),
  };

  const { licenseType = "ASL", organization } = mergedOptions;

  if (!isValidLicenseType(licenseType)) {
    throw new Error(`Invalid license type: ${licenseType}`);
  }

  // Get and prepare the license configuration
  const licenseConfig = LICENSES[licenseType];
  const licenseText = prepareLicenseText(licenseConfig.headerText, {
    organization,
  });

  // Create the formatted license comments
  const jsLicenseComment = createJsLicenseComment(licenseText);
  const pyLicenseComment = createPyLicenseComment(licenseText);

  const stats: StagedHeadersStats = {
    added: 0,
    updated: 0,
    total: 0,
    skipped: 0,
  };

  for (const file of files) {
    const ext = path.extname(file).toLowerCase();
    let operation: "added" | "updated" | undefined;

    try {
      if ([".ts", ".tsx", ".js", ".jsx"].includes(ext)) {
        operation = processJsLikeFile(file, jsLicenseComment);
      } else if (ext === ".py") {
        operation = processPythonFile(file, pyLicenseComment);
      } else {
        stats.skipped++;
        continue;
      }

      if (operation) {
        stats[operation]++;
        stats.total++;

        // Stage the modified file again
        execSync(`git add "${file}"`, { stdio: "ignore" });
      }
    } catch (error) {
      console.error(`Error processing file ${file}:`, error);
      stats.skipped++;
    }
  }

  return stats;
}

/**
 * Parse command line arguments
 */
function parseCommandLineArgs(): {
  options: StagedHeadersOptions;
  configPath?: string;
} {
  const args = process.argv.slice(2);
  const options: StagedHeadersOptions = {};
  let configPath: string | undefined;

  for (let i = 0; i < args.length; i++) {
    const arg = args[i];
    switch (arg) {
      case "--license":
        options.licenseType = args[++i] as LicenseType;
        break;
      case "--org":
        options.organization = args[++i];
        break;
      case "--config":
        configPath = args[++i];
        break;
      case "--notice":
        options.additionalNotice = args[++i];
        break;
      case "--root":
        options.rootDir = args[++i];
        break;
    }
  }

  return { options, configPath };
}

// Main execution
if (require.main === module) {
  try {
    const { options, configPath } = parseCommandLineArgs();
    const stagedFiles = getStagedFiles();

    if (stagedFiles.length === 0) {
      console.log("No applicable files staged for commit");
      process.exit(0);
    }

    const stats = processStageFiles(stagedFiles, options, configPath);

    // Print summary
    console.log("\nLicense Header Summary (Staged Files):");
    console.log("------------------------------------");
    console.log(`Added headers:   ${stats.added}`);
    console.log(`Updated headers: ${stats.updated}`);
    console.log(`Skipped files:   ${stats.skipped}`);
    console.log(`Total files:     ${stats.total}`);
    console.log("------------------------------------");

    if (stats.skipped > 0) {
      console.warn("\nWarning: Some files were skipped. Check the logs for details.");
    }
  } catch (error) {
    console.error("Error:", error);
    process.exit(1);
  }
}
