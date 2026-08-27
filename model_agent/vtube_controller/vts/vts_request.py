from __future__ import annotations

from typing import Any, Dict, Optional

from .vts import vts


class VTSRequest:
    """
    Request helper bound to a shared `vts` client.

    Provides a base `request()` to send any VTS message type, plus
    focused helpers like `set_param()` and `get_params()`.
    """

    def __init__(self, client: vts) -> None:
        self.client = client

    async def request(
        self,
        message_type: str,
        data: Optional[Dict[str, Any]] = None,
        *,
        wait: bool = True,
        timeout: float = 5.0,
    ) -> Dict[str, Any]:
        return await self.client._send(
            message_type,
            data=data,
            wait=wait,
            timeout=timeout,
        )

    async def set_param(
        self,
        *,
        param_id: str,
        value: float,
        mode: str = "set",
        weight: float = 1.0,
        face_found: bool = False,
        timeout: float = 3.0,
    ) -> Dict[str, Any]:
        """Set a parameter using InjectParameterDataRequest."""
        data = {
            "faceFound": bool(face_found),
            "mode": mode,
            "parameterValues": [
                {
                    "id": param_id,
                    "weight": float(weight),
                    "value": float(value),
                }
            ],
        }
        return await self.request(
            "InjectParameterDataRequest",
            data=data,
            wait=True,
            timeout=timeout,
        )

    async def set_list_params(
        self,
        *,
        values: Dict[str, float],
        mode: str = "set",
        weight: float = 1.0,
        face_found: bool = False,
        timeout: float = 3.0,
    ) -> Dict[str, Any]:
        """Set multiple parameters in one request.

        Accepts a mapping like {"Eye": 0.4, "Face": 0.5} and preserves
        the same data structure used by set_param (faceFound/mode/parameterValues).
        """
        parameter_values = [
            {
                "id": str(pid),
                "weight": float(weight),
                "value": float(val),
            }
            for pid, val in values.items()
        ]

        data = {
            "faceFound": bool(face_found),
            "mode": mode,
            "parameterValues": parameter_values,
        }

        return await self.request(
            "InjectParameterDataRequest",
            data=data,
            wait=True,
            timeout=timeout,
        )

    # async def set_list_params(
    #     self,
    #     *,
    #     param_id_list: list[str],
    #     value_list: list[float],
    #     mode: str = "set",
    #     weight: float = 1.0,
    #     face_found: bool = False,
    #     timeout: float = 10.0
    # ) -> Dict[str, Any]:
    #     data = {
    #         "faceFound": bool(face_found),
    #         "mode": mode,
    #         "parameterValues": [
    #             {
    #                 "id": param_id_list[i],
    #                 "weight": float(weight),
    #                 "value": float(value_list[i]),
    #             }
    #             for i , _ in enumerate(param_id_list)
    #         ],
    #     }
    #     return await self.request(
    #         "InjectParameterDataRequest",
    #         data=data,
    #         wait=True,
    #         timeout=timeout,
    #     )


    async def get_params(self, *, timeout: float = 5.0) -> Dict[str, Any]:
        """Request the list of input parameters (IDs) available in the current model."""
        return await self.request(
            "InputParameterListRequest",
            wait=True,
            timeout=timeout,
        )
    
    async def get_hotkeys(self, *, timeout: float = 5.0) -> Dict[str, Any]:
        "lấy danh sách hotkeys"
        return await self.request(
            "HotkeysInCurrentModelRequest",
            wait=True,
            timeout=timeout,
        )
    
    async def trigger_hotkey(self, hotkeyID: str, timeout: float = 5.0, itemInstanceID: Optional[str] = None) -> Dict[str, Any]:
        """
        Trigger hotkey. # TODO, handle `itemInstanceID`

        Args
        -----
            hotkeyID: str
                Hotkey name or unique id of hotkey to execute,
                can be obtained via `VTSRequest.requestHotKeyList()`
            itemInstanceID: str, optional
                Model ID of the hotkey. If left blank,
                it will trigger a hotkey for the currently loaded VTubeStudio model.

        Returns
        -------
            Organized message sending to ``Vtubestudio API``
        """
        msg_type = "HotkeyTriggerRequest"
        data: Dict[str, Any] = {"hotkeyID": hotkeyID}
        if itemInstanceID:
            data["itemInstanceID"] = itemInstanceID
        return await self.request(
            msg_type,
            data,
            wait=True,
            timeout=timeout,
        )
    
    async def add_custom_param(
        self, parameter: str, min=0, max=1, default_value=0, info="", timeout: float = 5.0
    ) -> Dict[str, Any]:
        """
        Add your own new tracking parameters and use them in your VTube Studio models

        Args
        -----------
        parameter : str
            Name of parameter
        min : float, optional
            Minimum bound for the parameter
        max : float, optional
            Maximum bound for the parameter
        default_value : float, optional
            Default value of this parameter
        info : str, optional
            Description of this parameter

        Returns
        -------
            the organized message sending to ``Vtubestudio API``
        """
        data = {
            "parameterName": parameter,
            "explanation": info,
            "min": min,
            "max": max,
            "defaultValue": default_value,
        }
        return await self.request(
            "ParameterCreationRequest",
            data,
            wait=True,
            timeout=timeout,
        )
    
    async def delete_custom_param(self, parameter: str, timeout: float= 5.0) -> Dict[str, Any]:
        """
        Delete custom parameter

        Args
        ----
        parameter: str
            Name of the parameter to delete

        Returns
        -------
            organized message sending to ``Vtubestudio API``
        """
        data = {"parameterName": parameter}
        return await self.request("ParameterDeletionRequest", data=data, timeout=timeout, wait=True,)