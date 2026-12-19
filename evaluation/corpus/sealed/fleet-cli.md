# calderctl command-line guide

calderctl is the command-line client for Calder Fleet. It can do most things the Fleet Console can and is meant for scripts and build pipelines.

## Installing

Download the installer from https://example.org/calderctl and run it with the directory that should receive the binary.

```sh
sh install-calderctl.sh --prefix /usr/local
```

To update calderctl, run the installer again; it replaces the binary and keeps the existing settings. calderctl checks for a newer release once every 12 days and prints a notice when one exists.

## Signing in

Create an API key in the Fleet Console and sign in once per machine. The key is saved locally and reused by later commands.

```sh
calderctl login --org north-depot
```

## Exit codes

Scripts can test the exit code of any calderctl command.

| Exit code | Meaning |
| --- | --- |
| 0 | The command succeeded |
| 2 | The arguments were invalid |
| 3 | The API key was rejected |
| 5 | The rollout was halted |
| 7 | The request timed out |

## Listing devices

Filters can be combined to narrow the device list. The example prints the stale devices of one device group.

```sh
calderctl devices list --group warehouse-east --status stale
```

## Pausing a rollout

Pass the rollout ID to stop a running rollout from starting further batches. Devices that already began installing finish the install.

```sh
calderctl rollout pause --id ro-7731
```

## Collecting diagnostics

A diagnostic archive contains the agent log, the last telemetry messages and the firmware history of one device. Collecting it does not interrupt the device.

```sh
calderctl diag collect --device dv-20418 --out diag.tar
```

## Environment variables

Environment variables override the saved settings for a single command.

- `CALDER_API_KEY` supplies the API key without signing in.
- `CALDER_REGION` selects the region that commands are sent to.
- `CALDER_TIMEOUT` sets the request timeout in seconds.
- `CALDER_NO_COLOR` turns off coloured output.

## Settings file

calderctl reads its settings from the file .calder/settings.conf in the home directory. The file is created by the first sign-in and can be edited by hand.
