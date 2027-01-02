"""The User Guide script against a small made-up app, so no checkout of the real one is needed."""
import re
import tempfile
import unittest
from pathlib import Path

from tools import build_guide
from tools.build_guide import KotlinError

PACKAGE = "package com.hexnext.themer.ui.guide\n"
MODEL = PACKAGE + '''
data class GuideLink(val label: String, val url: String)
enum class GuideParagraphKind { TEXT, BULLET, TIP, SUBHEADING }
data class GuideParagraph(
    val text: String,
    val kind: GuideParagraphKind = GuideParagraphKind.TEXT,
    val anchor: String? = null,
)
data class GuideTopic(
    val title: String,
    val blocks: List<GuideParagraph>,
    val links: List<GuideLink> = emptyList(),
    val id: String = "",
    val searchWords: List<String> = emptyList(),
)
data class GuideChapter(val id: String, val title: String, val intro: String, val topics: List<GuideTopic>)
'''
CONTENT = PACKAGE + '''
object GuideContent {
    const val TOPIC_ONE = "one_topic"
    private fun topic(id: String, title: String, vararg blocks: GuideParagraph) =
        GuideTopic(title = title, blocks = blocks.toList(), id = id)
    private fun GuideTopic.linked(vararg links: GuideLink) = copy(links = links.toList())
    fun chapters(resources: Resources): List<GuideChapter> {
        fun str(id: Int, vararg args: Any): String = resources.getString(id, *args)
        val path = listOf(str(R.string.settings), "Look").joinToString(" › ")
        return listOf(
            GuideChapter(id = "start", title = str(R.string.title), intro = str(R.string.intro), topics = buildList {
                add(topic(TOPIC_ONE, "One",
                    GuideParagraph(str(R.string.where, path)),
                    GuideParagraph("Section A", GuideParagraphKind.SUBHEADING, anchor = "part_a"),
                    GuideParagraph("1. First", GuideParagraphKind.BULLET),
                    GuideParagraph("2. Second", GuideParagraphKind.BULLET),
                    GuideParagraph("Try it", GuideParagraphKind.TIP),
                ).copy(searchWords = listOf("Alias"))
                    .linked(GuideLink("Questions (hex-one-themer.com)", "https://hex-one-themer.com/faq.html")))
                for (name in Edition.extras()) add(topic(name, name, GuideParagraph(name)))
                if (BuildConfig.POWER_EXEMPTION) add(topic("root", "Root", GuideParagraph("root only")))
            }),
        )
    }
}
'''
STRINGS = """<resources>
<string name="title">Start &amp; go</string>
<string name="intro">It\\'s "easy" \\u2013 really</string>
<string name="settings">Settings</string>
<string name="where">Open %1$s, 100%% safe</string>
</resources>"""
GRADLE = '''productFlavors {
    create("play") { buildConfigField("String", "A", "x")
        buildConfigField("boolean", "POWER_EXEMPTION", "false") }
    create("owner") {
        buildConfigField("boolean", "POWER_EXEMPTION", "true") }
}'''


class BuildGuideTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.app = Path(scratch.name)
        self.write("app/build.gradle.kts", GRADLE)
        self.write("app/src/main/java/GuideModel.kt", MODEL)
        self.write("app/src/main/java/GuideContent.kt", CONTENT)
        self.write("app/src/main/res/values/a.xml", STRINGS)
        self.write("app/src/play/java/Edition.kt", PACKAGE + "object Edition { fun extras() = listOf(\"Shop\") }")
        self.write("app/src/owner/java/Edition.kt", PACKAGE + "object Edition { fun extras() = listOf(\"Mine\") }")
        self.write("app/src/owner/res/values/a.xml",
                   '<resources><string name="x">Text only the private edition has</string></resources>')

    def write(self, name, text):
        path = self.app / "android" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def build(self):
        return build_guide.guide_html(build_guide.read_guide(self.app))

    def test_the_page_says_what_the_play_edition_says(self):
        page = self.build()
        self.assertIn("Start &amp; go", page)
        self.assertIn("It's easy – really", page)
        self.assertIn("<p>Open Settings › Look, 100% safe</p>", page)
        self.assertIn('<h3 class="guide-subhead" id="guide-part-a">Section A</h3>', page)
        self.assertIn('data-search="Alias"', page)
        self.assertIn("<ol><li>First</li><li>Second</li></ol>", page)
        self.assertIn('<p class="guide-tip"><b>Tip:</b> Try it</p>', page)
        self.assertIn('href="faq.html">Questions</a>', page)
        self.assertIn('id="guide-one-topic"', page)
        self.assertIn("Shop", page)
        self.assertIn("2 topics", page)
        for foreign in ("Mine", "root only"):
            self.assertNotIn(foreign, page)

    def test_option_names_stand_out_when_every_line_has_one(self):
        self.assertIn("<li><b>Bb:</b> 2</li>", build_guide.list_html(["Aa: 1", "Bb: 2", "Cc: 3"]))
        self.assertNotIn("<b>", build_guide.list_html(["Aa: 1", "Bb: 2", "No name here"]))

    def test_nested_classes_and_maps_are_known(self):
        self.write("app/src/play/java/Edition.kt", PACKAGE + '''
object Edition {
    data class App(val name: String)
    private val APPS = listOf(App("Shop"), App("Shop"), App("Mail"))
    private val TEXTS = linkedMapOf("Shop" to 1, "Mail" to 2, "Gone" to 3)
    fun extras() = buildList {
        val shown = APPS.map { it.name }
        for ((name, _) in TEXTS.filterKeys { it in shown }.entries.distinctBy { it.value }) add(name)
    }
}''')
        page = self.build()
        self.assertIn('id="guide-mail"', page)
        self.assertIn("3 topics", page)
        self.assertNotIn("Gone", page)

    def test_unknown_code_stops_the_run(self):
        self.write("app/src/main/java/GuideContent.kt", CONTENT.replace(".toList(), id", ".shuffled(), id"))
        with self.assertRaisesRegex(KotlinError, r"GuideContent\.kt:\d+: shuffled\(\)"):
            self.build()

    def test_a_missing_text_stops_the_run(self):
        self.write("app/src/main/res/values/a.xml", STRINGS.replace('name="intro"', 'name="other"'))
        with self.assertRaisesRegex(KotlinError, "intro"):
            self.build()

    def test_a_placeholder_without_a_value_stops_the_run(self):
        self.write("app/src/main/res/values/a.xml", STRINGS.replace("100%%", "%2$s"))
        with self.assertRaisesRegex(build_guide.GuideError, "where"):
            self.build()

    def test_text_of_another_edition_stops_the_run(self):
        self.write("app/src/main/java/GuideContent.kt",
                   CONTENT.replace('"Try it"', '"Text only the private edition has"'))
        with self.assertRaisesRegex(build_guide.GuideError, "another edition"):
            self.build()

    def test_only_the_block_of_the_page_changes(self):
        page = f"a{build_guide.BEGIN}old{build_guide.END}z"
        self.assertEqual(build_guide.replace_block(page, "new"), f"a{build_guide.BEGIN}\nnew\n{build_guide.END}z")
        with self.assertRaises(build_guide.GuideError):
            build_guide.replace_block("no block", "new")

    def test_the_published_page_has_one_guide_with_unique_links(self):
        page = (build_guide.SITE / "index.html").read_text(encoding="utf-8")
        block = page.split(build_guide.BEGIN)[1].split(build_guide.END)[0]
        ids = re.findall(r'id="([^"]+)"', page)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(block.count("<details"), block.count("</details>"))
        self.assertGreater(block.count('class="guide-topic"'), 20)


if __name__ == "__main__":
    unittest.main()
