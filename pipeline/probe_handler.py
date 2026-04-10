"""DeepStream pad probe handler — extracts person and fire/smoke detections per frame."""

import json
import logging
import pyds
from gi.repository import Gst

from pipeline.zone_manager import get_zones, check_intrusions
from pipeline.fire_event_handler import process_fire_detections

logger = logging.getLogger(__name__)

PERSON_CLASS_ID = 0
PRIMARY_GIE_UID = 1
SECONDARY_GIE_UID = 2

# Global references set by main.py at startup
mqtt_client = None
alert_dispatcher = None
snapshot_callback = None


def osd_sink_pad_probe(pad, info, u_data):
    """Probe attached to OSD sink pad. Runs per-batch."""
    gst_buffer = info.get_buffer()
    if not gst_buffer:
        return Gst.PadProbeReturn.OK

    batch_meta = pyds.gst_buffer_get_nvds_batch_meta(hash(gst_buffer))
    l_frame = batch_meta.frame_meta_list

    while l_frame is not None:
        try:
            frame_meta = pyds.NvDsFrameMeta.cast(l_frame.data)
        except StopIteration:
            break

        stream_id = frame_meta.source_id
        frame_num = frame_meta.frame_num
        persons = []
        fire_detections = []

        l_obj = frame_meta.obj_meta_list
        while l_obj is not None:
            try:
                obj_meta = pyds.NvDsObjectMeta.cast(l_obj.data)
            except StopIteration:
                break

            bbox = {
                "x1": obj_meta.rect_params.left,
                "y1": obj_meta.rect_params.top,
                "x2": obj_meta.rect_params.left + obj_meta.rect_params.width,
                "y2": obj_meta.rect_params.top + obj_meta.rect_params.height,
                "conf": obj_meta.confidence,
                "track_id": obj_meta.object_id,
            }

            if obj_meta.unique_component_id == PRIMARY_GIE_UID:
                if obj_meta.class_id == PERSON_CLASS_ID:
                    persons.append(bbox)
            elif obj_meta.unique_component_id == SECONDARY_GIE_UID:
                fire_detections.append({
                    **bbox,
                    "class_id": obj_meta.class_id,
                })

            try:
                l_obj = l_obj.next
            except StopIteration:
                break

        # --- Intrusion detection ---
        zones = get_zones()
        intrusions = check_intrusions(stream_id, persons, zones)
        for evt in intrusions:
            logger.info(
                "INTRUSION: zone=%s stream=%d track=%s",
                evt["zone_name"], stream_id, evt.get("track_id"),
            )
            if mqtt_client:
                mqtt_client.publish("security/intrusion", json.dumps(evt))
            if alert_dispatcher:
                alert_dispatcher.dispatch(evt)
            if snapshot_callback:
                snapshot_callback(stream_id, frame_num, evt)

        # --- Fire/smoke detection ---
        fire_events = process_fire_detections(
            stream_id, fire_detections,
            mqtt_client=mqtt_client,
            alert_dispatcher=alert_dispatcher,
        )
        for evt in fire_events:
            if snapshot_callback:
                snapshot_callback(stream_id, frame_num, evt)

        try:
            l_frame = l_frame.next
        except StopIteration:
            break

    return Gst.PadProbeReturn.OK
