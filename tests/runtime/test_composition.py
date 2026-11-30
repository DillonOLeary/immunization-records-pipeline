"""Production wiring, without the cloud: only the storage client and the
secret reader are replaced; the composition itself is the real one."""

import mn_immunization.runtime.composition as composition
from mn_immunization.adapters.drive.delivery import GoogleDriveDelivery
from mn_immunization.workflow.settings import Settings
from tests.fakes import DISTRICT, FakeBucket, FakeStorageClient


def build(monkeypatch, **settings):
    bucket = FakeBucket("data-bucket")
    monkeypatch.setattr(
        composition, "get_storage_client", lambda: FakeStorageClient(bucket)
    )
    monkeypatch.setattr(composition, "secret_reader", lambda project: {}.__getitem__)
    settings = Settings(data_bucket="data-bucket", time_zone=DISTRICT, **settings)
    return composition.build_services(settings)


def test_a_drive_folder_wires_drive_delivery_to_it(monkeypatch):
    services = build(monkeypatch, drive_folder_id="folder-1")

    assert isinstance(services.delivery, GoogleDriveDelivery)
    assert services.delivery.folder_id == "folder-1"


def test_no_drive_folder_means_no_delivery(monkeypatch):
    services = build(monkeypatch)

    assert services.delivery is None


def test_the_district_comes_from_settings(monkeypatch):
    services = build(
        monkeypatch,
        schools=(("2542", "FHMS"), ("887", "GEMS")),
        ic_base_url="https://ic.test/campus",
    )

    schools = [(s.id, s.name) for s in services.district.schools]
    assert schools == [("2542", "FHMS"), ("887", "GEMS")]
    assert services.district.open_rosters is not None


def test_without_infinite_campus_rosters_are_on_file(monkeypatch):
    services = build(monkeypatch, schools=(("2542", ""),))

    assert [(s.id, s.name) for s in services.district.schools] == [("2542", "2542")]
    assert services.district.open_rosters is None
