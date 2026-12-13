# DSPBridge has moved

The service, helpers, naming patch and tests now live in [kstirman/dspbridge](https://github.com/kstirman/dspbridge).

## Persistent DSPBridge

If your existing service loads helpers from this checkout, migrate before updating Frame. Back up the unit and settings, install the [standalone checkout](https://github.com/kstirman/dspbridge#installation) on the mounted volume and change both helper paths in your private unit. Keep the existing vendor executable, digest, network controls, settings and device IDs. Verify the unit, reload the user manager, restart DSPBridge and confirm discovery. Use the previous checkout and unit together for rollback.

Frame only observes the final renderer. It requires no DSPBridge installation.
