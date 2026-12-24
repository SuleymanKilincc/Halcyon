"""The search for new models (bench/new_models.py), on small copies of the pages it reads."""

from datetime import datetime, timezone

import pytest

from bench import new_models as nm

NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)


def card(name, when, *labels, about="A model."):
    spans = "".join(f'<span class="bg-indigo-50 text-indigo-600">{x}</span>' for x in labels)
    return (f'<li><a href="/library/{name}" class="group"><p class="text-md">{about}</p>{spans}'
            f'<span class="bg-[#ddf4ff] text-blue-600">9b</span><span title="{when} 12:33 AM UTC"></span></a></li>')


def tags(name, *builds):
    # Every tag is on the page twice, for narrow and for wide screens.
    return "".join(f'<a href="/library/{name}:{tag}" class="{wide}">{name}:{tag}</a><p>{size}</p>'
                   for tag, size in builds for wide in ("md:hidden", "group-hover:underline"))


def search(pages, days=8):
    return nm.find(days, NOW, lambda url: pages[url.removeprefix(nm.LIBRARY)])


def test_reads_name_abilities_and_date():
    page = card("mimo", "Dec 19, 2026", "tools", "thinking", about="Mistral&#39;s\n  model")
    assert nm.read_library(page) == [
        nm.Model("mimo", "Mistral's model", ("tools", "thinking"), datetime(2026, 12, 19, tzinfo=timezone.utc))]


def test_a_size_range_counts_as_its_larger_end_and_each_tag_once():
    page = tags("m", ("9b", "5.6GB - 5.8GB"), ("tiny", "800MB"))
    assert nm.read_builds("m", page) == [nm.Build("9b", 5.8), nm.Build("tiny", 0.8)]


def test_only_what_can_run_here_is_kept():
    builds = [nm.Build("latest", 6.6), nm.Build("9b", 6.6), nm.Build("30b", 19), nm.Build("26b-a4b", 18),
              nm.Build("95b-a7b", 54), nm.Build("2b-mlx-bf16", 4.4)]
    assert [b.tag for b in nm.fitting(builds)] == ["26b-a4b", "9b"]


def test_a_model_with_only_a_latest_tag_is_not_lost():
    assert nm.fitting([nm.Build("latest", 5)]) == [nm.Build("latest", 5)]


def test_old_models_and_those_without_tools_are_not_opened():
    found = search({"?sort=newest": card("old", "Dec 1, 2026", "tools") + card("mute", "Dec 23, 2026", "vision")
                    + card("good", "Dec 20, 2026", "tools"),
                    "/good/tags": tags("good", ("9b", "6.6GB"))})
    assert [(m.name, [b.tag for b in builds]) for m, builds in found] == [("good", ["9b"])]
    text = nm.report(found, markdown=True)
    assert "- [ ] **[good](https://ollama.com/library/good)**" in text and "9b 6.6 GB" in text


def test_a_model_that_runs_only_on_their_servers_is_skipped():
    assert search({"?sort=newest": card("far", "Dec 20, 2026", "tools"),
                   "/far/tags": '<a href="/library/far:cloud">far:cloud</a>'}) == []


def test_a_changed_page_fails_instead_of_reporting_nothing_new():
    with pytest.raises(nm.PageChanged):
        search({"?sort=newest": "<html>new design</html>"})
    with pytest.raises(nm.PageChanged):
        search({"?sort=newest": card("m", "Dec 20, 2026", "tools"), "/m/tags": "<html>new design</html>"})


def test_neighbours_on_a_page_do_not_lend_each_other_anything():
    page = card("mute", "Dec 23, 2026", "vision") + card("good", "Dec 20, 2026", "tools")
    assert [m.can for m in nm.read_library(page)] == [("vision",), ("tools",)]
    builds = '<a href="/library/m:cloud">m:cloud</a><p>-</p>' + tags("m", ("9b", "6.6GB"))
    assert nm.read_builds("m", builds) == [nm.Build("9b", 6.6)]


@pytest.mark.parametrize("tag", ["30b", "latest"])
def test_experts_named_only_in_the_description_are_kept(tag):
    pages = {"?sort=newest": card("bolt", "Dec 20, 2026", "tools", about="An open mixture-of-experts model.")
             + card("dense", "Dec 20, 2026", "tools"),
             "/bolt/tags": tags("bolt", (tag, "19GB")), "/dense/tags": tags("dense", (tag, "19GB"))}
    assert [m.name for m, _ in search(pages)] == ["bolt"]


def test_labels_that_are_no_longer_recognised_fail():
    page = card("m", "Dec 20, 2026", "tools").replace("text-indigo-600", "text-sky-600")
    with pytest.raises(nm.PageChanged):
        search({"?sort=newest": page})


def test_a_model_is_reported_once():
    pages = {"?sort=newest": card("good", "Dec 20, 2026", "tools") + card("good-2", "Dec 20, 2026", "tools"),
             "/good/tags": tags("good", ("9b", "6.6GB")), "/good-2/tags": tags("good-2", ("9b", "6.6GB"))}
    first = nm.report([f for f in search(pages) if f[0].name == "good"], markdown=True)
    again = nm.find(8, NOW, lambda url: pages[url.removeprefix(nm.LIBRARY)], reported=first)
    assert [m.name for m, _ in again] == ["good-2"]
