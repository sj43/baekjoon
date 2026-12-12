import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import statement  # noqa: E402

# Mirrors acmicpc.net's markup, including its hidden empty sections and the stray
# `</section>` that follows a sample explanation.
PAGE = """<html><body>
<h1><span class="printable">1234번 - </span><span id="problem_title">Echo</span>
<span class="problem-label problem-label-spj">스페셜 저지</span></h1>
<section id="description"  class="problem-section">
<div class="headline"><h2>문제</h2></div>
<div id="problem_description" class="problem-text">
<p>$N$개의 수 <img alt="" src="/upload/images/a.png"></p>
<div class="note"><p>중첩</p></div>
</div>
</section>
<section id="input"  class="problem-section"><div class="headline"><h2>입력</h2></div>
<div id="problem_input" class="problem-text"><p>첫째 줄에 $N$이 주어진다.</p></div></section>
<section id="output"  class="problem-section"><div class="headline"><h2>출력</h2></div>
<div id="problem_output" class="problem-text"><p>답을 출력한다.</p></div></section>
<section id="limit" style="display:none;" class="problem-section"><div class="headline"><h2>제한</h2></div>
<div id="problem_limit" class="problem-text">
</div></section>
<section id="sampleinput1"><div class="headline"><h2>예제 입력 1
<button type="button" class="btn btn-link copy-button">복사</button></h2></div>
<pre class="sampledata" id="sample-input-1">1 3
</pre></section>
<section id="sampleoutput1"><div class="headline"><h2>예제 출력 1
<button type="button" class="btn btn-link copy-button">복사</button></h2></div>
<pre class="sampledata" id="sample-output-1">0.33
</pre></section>
<section id="sample_explain_1" class="problem-section">
<div id="problem_sample_explain_1" class="problem-text"><p>10<sup>-9</sup> 이하의 오차를 허용한다.</p></div>
</section>
</section>
<section id="hint" class="problem-section"><div class="headline"><h2>힌트</h2></div>
<div id="problem_hint" class="problem-text"><p>잘 생각해 보자.</p></div></section>
<section id="source"><div class="headline"><h2>출처</h2></div><ul><li>baekjoon</li></ul></section>
</body></html>"""


class ExtractTests(unittest.TestCase):
    def test_sections_labels_and_explains(self):
        s = statement.extract(PAGE)
        self.assertEqual(s["labels"], ["스페셜 저지"])
        self.assertEqual([x["heading"] for x in s["sections"]], ["문제", "입력", "출력", "힌트"])
        self.assertEqual(s["sections"][0]["id"], "description")
        self.assertIn("$N$", s["sections"][0]["html"])
        self.assertIn('src="https://www.acmicpc.net/upload/images/a.png"', s["sections"][0]["html"])
        self.assertIn("<div><p>중첩</p></div>", s["sections"][0]["html"])
        self.assertIn("오차", s["explains"][1])
        self.assertEqual(list(s["explains"]), [1])

    def test_page_without_sections(self):
        self.assertEqual(statement.extract("<html><body></body></html>"),
                         {"labels": [], "sections": [], "explains": {}})


class SanitizeTests(unittest.TestCase):
    def test_removes_scripts_handlers_and_styles(self):
        out = statement.sanitize_html('<p style="color:red" onclick="x()">a<script>alert(1)</script>'
                                      '<b><script>bad()</script>b</b><img src="x.png" onerror="y()"></p>')
        self.assertEqual(out, '<p>a<b>b</b><img src="https://www.acmicpc.net/x.png" '
                              'referrerpolicy="no-referrer" loading="lazy"></p>')

    def test_unsafe_and_relative_urls(self):
        out = statement.sanitize_html('<a href=" JaVaScRiPt:alert(1)">x</a><a href="//evil.example/p">y</a>'
                                      '<a href="&#106;ava&#x09;script:z()">w</a>'
                                      '<img src="data:image/png;base64,AAAA">')
        self.assertNotIn("javascript", out.lower())
        self.assertNotIn("data:", out)
        self.assertIn('href="https://evil.example/p" target="_blank" rel="noopener noreferrer"', out)
        self.assertTrue(out.startswith("x<a "))

    def test_unknown_tags_keep_text_dangerous_tags_drop_content(self):
        self.assertEqual(statement.sanitize_html("<font>keep</font><iframe>gone</iframe><style>p{}</style>"), "keep")

    def test_void_dangerous_tags_do_not_swallow_the_rest(self):
        self.assertEqual(statement.sanitize_html('<input value="x">after<embed src="y">end'), "afterend")

    def test_escapes_text_and_balances_tags(self):
        self.assertEqual(statement.sanitize_html("<td colspan=\"2\" rowspan=\"x\">a &lt;b&gt; &amp;</td></i><ul><li>x"),
                         '<td colspan="2">a &lt;b&gt; &amp;</td><ul><li>x</li></ul>')

    def test_malformed_url_drops_only_that_link(self):
        self.assertIsNone(statement.clean_url("http://[::1/x"))
        self.assertEqual(statement.sanitize_html('<p><a href="http://[bad/">a</a><img src="//[x">b</p>'), "<p>ab</p>")


if __name__ == "__main__":
    unittest.main()
