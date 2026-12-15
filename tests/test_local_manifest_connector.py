"""The local manifest connector reads products strictly and safely."""

import json

import pytest

from openvisionsearch.connectors import ChangeOperation, ConnectorFactory
from openvisionsearch.core.errors import BadRequestError
from openvisionsearch.models import Source
from openvisionsearch.services.image_loader import ImageLoader
from tests.v1_helpers import RED, product


@pytest.fixture
def factory(v1):
    return v1.connector_factory


def build(factory: ConnectorFactory, path: str = "shop", **config):
    return factory.build(
        Source(
            id="src",
            tenant_id="t",
            type="local_manifest",
            name="Main",
            config={"path": path, **config},
        )
    )


def test_reads_every_field_and_reports_a_full_snapshot(v1, factory) -> None:
    shop = v1.shop()
    shop.write(
        [
            product(
                "SHOE-1",
                shop.image("images/shoe.png", RED),
                "https://cdn.shop.example/shoe-side.jpg",
                title=" Red Shoe ",
                category="shoes",
                price=79,
                in_stock=True,
                attributes={"color": "red"},
                source_url="https://shop.example/p/shoe-1",
            )
        ]
    )

    page = build(factory).iter_changes(None)

    assert page.complete_snapshot and not page.has_more and not page.errors
    [change] = page.changes
    assert change.operation is ChangeOperation.UPSERT
    assert change.product.title == "Red Shoe"
    assert change.product.price == 79.0
    assert change.product.images == (
        "images/shoe.png",
        "https://cdn.shop.example/shoe-side.jpg",
    )
    assert page.next_cursor.startswith("sha256:")


def test_bad_lines_are_reported_with_their_id_when_known(v1, factory) -> None:
    shop = v1.shop()
    shop.write(
        [
            product("OK", "a.png"),
            product("BAD-PRICE", "a.png", price="cheap"),
            product("TYPO", "a.png", in_stok=True),
            product("OK", "b.png"),
            product("XSS", "a.png", source_url="javascript:alert(1)"),
        ],
        raw_lines=["{not json", json.dumps({"title": "no id", "images": ["a.png"]})],
    )

    page = build(factory).iter_changes(None)

    assert [change.external_id for change in page.changes] == ["OK"]
    errors = {(error.external_id, error.message.split(";")[0]) for error in page.errors}
    assert ("BAD-PRICE", '"price" must be a number') in errors
    assert ("OK", "Duplicate product id") in errors
    assert ("XSS", '"source_url" must be an http or https URL') in errors
    assert any(
        error.external_id == "TYPO" and "in_stok" in error.message
        for error in page.errors
    )
    unidentified = [error for error in page.errors if error.external_id is None]
    assert len(unidentified) == 2


def test_an_image_path_cannot_escape_the_source_folder(v1, factory) -> None:
    (v1.source_root / "secret.png").write_bytes(b"not for you")
    shop = v1.shop()
    shop.write([product("P", "../secret.png")])

    with pytest.raises(BadRequestError) as caught:
        build(factory).open_image("../secret.png")
    assert caught.value.code == "IMAGE_PATH_NOT_ALLOWED"


def test_validation_explains_a_missing_manifest(v1, factory) -> None:
    v1.shop().folder.mkdir()

    result = build(factory).validate()

    assert not result.ok
    assert "catalogue.jsonl" in result.message


@pytest.mark.parametrize(
    ("source_type", "config", "code"),
    [
        ("ftp", {"path": "shop"}, "UNKNOWN_SOURCE_TYPE"),
        ("local_manifest", {}, "INVALID_SOURCE_CONFIG"),
        ("local_manifest", {"path": "shop", "password": "x"}, "INVALID_SOURCE_CONFIG"),
        (
            "local_manifest",
            {"path": "shop", "manifest": "../x.jsonl"},
            "INVALID_SOURCE_CONFIG",
        ),
        ("local_manifest", {"path": "../outside"}, "SOURCE_PATH_NOT_ALLOWED"),
        ("local_manifest", {"path": "/etc"}, "SOURCE_PATH_NOT_ALLOWED"),
    ],
)
def test_source_config_is_validated(factory, source_type, config, code) -> None:
    with pytest.raises(BadRequestError) as caught:
        factory.normalize_config(source_type, config)
    assert caught.value.code == code


def test_content_hash_changes_with_image_order_but_not_with_dict_order() -> None:
    from openvisionsearch.connectors import SourceProduct

    first = SourceProduct(external_id="P", images=("a", "b"), attributes={"x": 1, "y": 2})
    same = SourceProduct(external_id="P", images=("a", "b"), attributes={"y": 2, "x": 1})
    reordered = SourceProduct(
        external_id="P", images=("b", "a"), attributes={"x": 1, "y": 2}
    )

    assert first.content_hash() == same.content_hash()
    assert first.content_hash() != reordered.content_hash()


def test_loader_reads_bytes_without_decoding(tmp_path) -> None:
    from openvisionsearch.core.config import Settings

    (tmp_path / "x.png").write_bytes(b"\x89PNG-ish")
    loader = ImageLoader(settings=Settings())

    raw = loader.read_file("x.png", root=tmp_path)

    assert raw.data == b"\x89PNG-ish"
    assert raw.extension == ".png"


def test_a_symlink_out_of_the_source_root_is_refused(v1, factory, tmp_path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (v1.source_root / "sneaky").symlink_to(outside, target_is_directory=True)

    with pytest.raises(BadRequestError) as caught:
        factory.normalize_config("local_manifest", {"path": "sneaky"})
    assert caught.value.code == "SOURCE_PATH_NOT_ALLOWED"


def test_a_sibling_folder_sharing_the_root_prefix_is_refused(v1, factory) -> None:
    """'/sources-evil' starts with '/sources' but is not inside it."""
    sibling = v1.source_root.parent / (v1.source_root.name + "-evil")
    sibling.mkdir()

    with pytest.raises(BadRequestError):
        factory.normalize_config("local_manifest", {"path": str(sibling)})
