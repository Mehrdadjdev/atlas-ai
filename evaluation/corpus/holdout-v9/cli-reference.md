# vessant command-line reference

The vessant client talks to Vessant Lab Hub from a terminal. It is meant for scripted uploads, bulk exports and scheduled jobs, and it offers the same operations on runs and projects as the web console.

## Installing

Download the installer from https://downloads.example.com/vessant and pass the directory that should receive the program.

```sh
sh install-vessant.sh --dir /opt/vessant
```

The client does not update itself. Run the installer again to move to a newer version; profiles are kept. The installed version is printed by the following command.

```sh
vessant version
```

## Signing in

The client signs in with an API key. Run the command once per machine and paste the key when asked. The key is stored in the profile and used by later commands.

```sh
vessant auth login --org northfield-lab
```

## Profiles

A profile holds the organization, the default workspace and the stored key. Profiles are kept in the file .vessant/profiles.conf in the home directory. The profile named default is used unless another one is selected.

## Uploading a run

Point the command at a folder, and every file in it becomes part of one run. The project and the instrument are required.

```sh
vessant runs upload --project stability-q3 --instrument hplc-02 ./results
```

## Exporting a run

An export writes the run metadata and notes to one file. Add --with-files to download the result files next to it.

```sh
vessant runs export --run r-58213 --format json --out run-58213.json
```

## Restoring an archived run

Runs in the Archive tier must be restored before they can be exported. The command returns at once; add --wait to block until the files are available.

```sh
vessant runs restore --run r-40977 --wait
```

## Listing runs

List commands print 50 items per page. Pass --limit to change the page size, up to 500 items.

```sh
vessant runs list --project stability-q3 --status unsigned
```

## Scheduled jobs

A job that runs without a person present should use a key that belongs to a member created for that purpose, so that the job keeps working when someone leaves the organization. Give that member the Analyst role if the job only uploads.

## Exit codes

| Exit code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Unexpected error |
| 2 | Invalid arguments |
| 4 | Sign-in failed or key expired |
| 6 | Run or project not found |
| 8 | Plan limit reached |
| 9 | Timed out waiting for Lab Hub |

## Environment variables

Environment variables take precedence over the profile for the command they are set for.

- `VESSANT_API_KEY` supplies the key without a stored profile.
- `VESSANT_PROFILE` selects the profile to use.
- `VESSANT_WORKSPACE` overrides the default workspace.
- `VESSANT_OUTPUT` sets the output format to table or json.
- `VESSANT_CA_FILE` points to an extra certificate file for inspecting proxies.

## Global options

- `--profile` selects a profile for one command.
- `--quiet` suppresses progress bars and notices.
- `--no-input` fails instead of asking a question, which suits scheduled jobs.
