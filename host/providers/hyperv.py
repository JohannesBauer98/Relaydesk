from . import base
from .base import LocalVM


class HyperV(LocalVM):
    def _invoke(self, operation):
        # Both the cmdlet and the canonical GUID are independent of server input.
        return base.run(
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            f"$ErrorActionPreference='Stop'; $vm=Get-VM -Id '{self.vm}'; " + operation,
        )

    def status(self):
        state = self._invoke("$vm.State.ToString()")
        return {
            "Off": "off",
            "Running": "running",
            "Saved": "suspended",
            "Paused": "suspended",
        }.get(state, "unknown")

    def _perform(self, action):
        self._invoke(
            {
                "start": "$vm | Start-VM",
                "resume": "if ($vm.State -eq 'Paused') {$vm | Resume-VM} "
                "elseif ($vm.State -eq 'Saved') {$vm | Start-VM} else {throw 'State changed'}",
                "suspend": "$vm | Save-VM",
                "shutdown": "$vm | Stop-VM -Confirm:$false",
            }[action]
        )
