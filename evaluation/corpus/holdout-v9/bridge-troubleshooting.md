# Vessant Bridge troubleshooting guide

Vessant Bridge is the service that runs on an instrument workstation, picks up result files and sends them to Vessant Lab Hub. This guide explains how to read its status, what its error codes mean and how to recover from the most common problems. The commands shown are run in a terminal on the workstation by a local administrator.

## Reading the status indicator

The Bridge shows a coloured indicator in the notification area of the workstation. Opening the Bridge window from the indicator shows the paired instruments and the time of the last upload.

| Indicator | Meaning |
| --- | --- |
| Solid green | Paired and idle |
| Flashing green | Uploading files |
| Amber | Lab Hub cannot be reached and files are being spooled |
| Red | Stopped after an error that needs attention |
| Grey | Not paired with any instrument |

The same information is available in text form, together with the number of files waiting in the spool.

```sh
vbridge status --verbose
```

## Log files

The Bridge writes its log to logs/bridge.log inside the installation directory. A new log file is started when the current one reaches 25 MB. Each line begins with the time in UTC and the log level, and error lines also carry a VB code.

To see more detail while reproducing a problem, raise the log level. Set it back to info afterwards, because debug logging slows uploads noticeably.

```sh
vbridge config set log.level debug
```

## Error codes

Every error in the log and in the Bridge window carries a code. The sections below describe the codes that administrators meet most often.

### VB-1107

VB-1107 means the pairing code was rejected, either because it had expired or because it had already been used. Ask a Steward to generate a new pairing code in Lab Hub and pair the Bridge again.

### VB-1420

VB-1420 is raised when the workstation clock differs from Lab Hub time by more than 4 minutes. Uploads are paused, because the timestamps of the runs would be unreliable. Correct the clock or switch on time synchronisation on the workstation. The Bridge resumes by itself once the clocks agree.

### VB-2015

VB-2015 means the Bridge cannot read a watch folder. In most cases the service account has lost its permission on the folder, or a network drive has been disconnected.

The Bridge tries again after 10 minutes.

### VB-2260

VB-2260 is reported when a result file is still locked by the instrument software. This is normal during long acquisitions and needs no action unless it lasts for hours.

The Bridge tries again after 2 minutes.

### VB-3051

VB-3051 appears when the local spool is full. New files stay in the watch folder and are not lost, but nothing more is picked up until space is available. Restore the connection to Lab Hub so that the spool can drain, or move the spool to a larger disk.

### VB-3300

VB-3300 means that the checksum computed by Lab Hub after an upload did not match the checksum computed on the workstation. The Bridge discards the uploaded copy and sends the file again.

The Bridge tries again after 30 seconds. After 5 failed attempts the file is moved to quarantine.

### VB-4102

VB-4102 means the parser profile could not read a file, usually because the instrument software was updated and its export layout changed. The file is moved to quarantine and the rest of the folder is processed normally.

### VB-5008

VB-5008 is raised when the secure connection to Lab Hub cannot be established. The usual cause is a proxy that inspects encrypted traffic and presents its own certificate. Add the root certificate of the proxy to the Bridge trust store, or exclude the Lab Hub address from inspection.

## Files that are not picked up

When a new result file does not appear in Lab Hub and the log shows no error, the Bridge has usually not recognised the file as finished or as part of a watch folder. Check the following points in this order.

- The file is inside a watch folder or one of its sub-folders.
- The file name matches the filter of the watch folder, if a filter is set.
- The instrument software has closed the file.
- The file is not empty, because files of zero length are skipped.

## Quarantine

Files that could not be processed are moved to the quarantine folder next to the spool, so that one bad file never blocks the rest. Quarantined files are kept for 21 days and are then deleted from the workstation. The original in the watch folder is not touched.

To process a quarantined file again after the cause has been fixed, open the Bridge window, select the file under Quarantine and choose Reprocess.

## Moving the spool

The spool should be on a local disk with plenty of free space. To move it, stop the Bridge, set spool.path to the new folder and start the Bridge again. Files that were waiting in the old spool are moved automatically at the first start.

## Restarting the Bridge

Restarting is safe at any time, because an interrupted upload is continued and no file is sent twice.

```sh
vbridge service restart
```

If the service does not come back within one minute, look at the last lines of the log for a VB code.

## Working through a proxy

The Bridge uses the proxy that was entered during installation. A changed proxy address can be set without reinstalling.

```sh
vbridge config set proxy.url http://proxy.example.net:3128
```

Proxies that ask for a user name and password are supported. Enter the credentials in the Bridge window rather than on the command line, so that they do not end up in the terminal history.

## Slow uploads

The Bridge window shows the upload speed of each file. If uploads are slow only during the working day, the site connection is probably shared with other traffic, and nothing is wrong with the Bridge. If they are slow at all times, run the connection test, which sends a test file of 50 MB to Lab Hub and reports the speed it measured.

```sh
vbridge net test
```

## Duplicate runs

The Bridge recognises a file it has already sent by its checksum. Copying an old result folder back into a watch folder therefore does not create duplicate runs. A file that was changed after its upload is sent as a new version of the same run.

## Collecting a support bundle

A support bundle packs the recent log files, the configuration with secrets removed and the names of the spooled files into one archive. It never contains instrument result files.

```sh
vbridge bundle create --days 3 --out bundle.zip
```

## Before you contact support

1. Note the VB code and the time at which it first appeared.
2. Check the status page at https://status.example.org for a current incident.
3. Restart the Bridge once and see whether the error returns.
4. Create a support bundle while the problem is still visible.
5. Open a request in the support portal and attach the bundle.
