"""Standalone browser acceptance run with ephemeral fictional users and documents."""

import asyncio
import os
import re

from aiohttp import web
from playwright.async_api import async_playwright, expect

from approval.web import app, ORIGIN
from tests.support import Fixture


async def check_scanner(page, button, fixture, kiosk=False):
    import base64
    from http.server import ThreadingHTTPServer
    from threading import Thread
    import pymupdf
    from scripts.lobby_scanner import ADDRESS, make_handler

    images = []
    for text in ("First scan", "Corrected scan"):
        body = fixture.school_pdf([("수학", text)])
        with pymupdf.open(stream=body, filetype="pdf") as doc:
            images.append(doc[0].get_pixmap(dpi=200).tobytes("jpeg"))
    final_page = images[-1]
    origin = await page.evaluate("location.origin")
    server = ThreadingHTTPServer(ADDRESS, make_handler(origin, lambda: images.pop(0)))
    worker = Thread(target=server.serve_forever)
    worker.start()
    posts = []
    endpoint = origin + ("/api/kiosk/scan" if kiosk else "/api/docs")
    page.on("request", lambda r: posts.append(r.post_data_json)
            if r.url == endpoint and r.method == "POST" else None)
    try:
        await expect(button("확인 후 제출")).to_be_disabled()
        await button("스캔 시작").click()
        preview = page.get_by_alt_text("제출 전 기안서 미리보기")
        await expect(preview).to_be_visible()
        first = await preview.get_attribute("src")
        await button("다시 스캔").click()
        await expect(preview).not_to_have_attribute("src", first)
        await expect(button("확인 후 제출")).to_be_enabled()
        assert not posts
        await button("확인 후 제출").click()
        if kiosk:
            await expect(page.get_by_role("heading", name="기안서 접수 완료")).to_be_visible()
            await expect(page.locator("#dialog-body .code")).to_have_text(
                re.compile(r"[A-Z0-9]{5}-[A-Z0-9]{5}")
            )
            await button("확인").click()
        else:
            await expect(page.locator("#toast")).to_contain_text("접수번호")
        await expect(preview).to_have_count(0)
        assert len(posts) == 1 and base64.b64decode(posts[0]["file"]) == final_page
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


async def run():
    f = Fixture()
    f.school()
    application = app(worker=False)
    # Reserve a loopback port before constructing the same-origin form policy.
    import socket

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    origin = "http://127.0.0.1:" + str(sock.getsockname()[1])
    application[ORIGIN] = origin
    runner = web.AppRunner(application, access_log=None)
    await runner.setup()
    await web.SockSite(runner, sock).start()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                executable_path=os.getenv("CHROMIUM_BIN"), args=["--no-sandbox"]
            )
            page = await browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(15000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto(origin)
            await expect(
                page.get_by_role("heading", name="기안서 진행 현황")
            ).to_be_visible()
            assert await page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )

            def button(text):
                return page.get_by_role("button", name=text, exact=True)

            async def decide(label):
                async with page.expect_response(
                    lambda response: response.url.endswith("/decision")
                ) as pending:
                    await button(label).click()
                response = await pending.value
                assert response.ok, await response.text()

            async def student(start):
                await button(start).click()
                await page.get_by_label("학번", exact=True).fill("2601")
                await page.get_by_label("PIN", exact=True).fill(f.pin)
                await button("로그인").click()

            async def staff(id, admin=False):
                await button("교직원 로그인").click()
                await page.get_by_label("접속 권한").select_option(
                    "admin" if admin else "staff"
                )
                await page.get_by_label("교직원 ID 또는 이메일").fill(id)
                await page.get_by_label("비밀번호", exact=True).fill(f.secret)
                await button("로그인").click()

            async def logout():
                await button("로그아웃").click()
                await expect(button("교직원 로그인")).to_be_visible()

            await student("기안서 제출")
            await button("기존 파일로 접수").click()
            await page.locator('input[type="file"]').set_input_files(
                {
                    "name": "Computer Lab.pdf",
                    "mimeType": "application/pdf",
                    "buffer": f.school_pdf(),
                }
            )
            await button("접수하기").click()
            await expect(page.locator("#toast")).to_contain_text("접수번호")
            await expect(
                page.get_by_label("과목별 상태").get_by_text("수학 대기")
            ).to_be_visible()
            await logout()
            await staff("science")
            await page.locator(".docrow").click()
            await page.get_by_label("사유", exact=False).fill("실험 장비 점검")
            await button("과목 전체 거절").click()
            await expect(button("다시 수정하기")).to_be_visible()
            await button("다시 수정하기").click()
            await decide("임시 저장")
            await logout()
            await expect(page.get_by_text("실험 장비 점검")).to_have_count(0)
            await student("수정내용 확인하기")
            await page.locator(".docrow").click()
            await expect(page.get_by_text("실험 장비 점검")).to_have_count(0)
            await expect(
                page.get_by_label("과목별 상태").get_by_text("과학 대기")
            ).to_be_visible()
            await logout()

            await staff("science")
            await page.locator(".docrow").click()
            await button("과목 전체 거절").click()
            await decide("과학 과목 거절하기")
            await logout()
            await student("수정내용 확인하기")
            await page.locator(".docrow").click()
            await expect(page.get_by_text("실험 장비 점검", exact=True)).to_be_visible()
            await expect(
                page.get_by_label("과목별 상태").get_by_text("과학 거절", exact=True)
            ).to_be_visible()
            await page.clock.install()
            await page.clock.fast_forward(31000)
            await expect(button("교직원 로그인")).to_be_visible()
            await expect(page.get_by_text("실험 장비 점검")).to_have_count(0)
            for person in ("teacher", "deputy", "principal"):
                await staff(person)
                await page.locator(".docrow").click()
                if person == "teacher":
                    await page.get_by_text(
                        "줄 선택으로 취소선 긋기", exact=True
                    ).click()
                    await page.get_by_label("줄의 시작 위치 (%)", exact=True).fill("5")
                    await page.get_by_label("줄의 끝 위치 (%)", exact=True).fill("15")
                    await button("취소선 추가").click()
                await decide("결재 완료")
                await logout()
            await expect(
                page.get_by_label("과목별 상태").get_by_text("수학 일부 사용 가능")
            ).to_be_visible()
            await expect(page.get_by_label("과목별 상태").locator("del", has_text="과학")).to_be_visible()
            await page.set_viewport_size({"width": 1280, "height": 850})
            await staff("office", admin=True)
            await page.locator(".docrow").click()
            link = page.get_by_role("link", name="승인본 출력 · 다운로드")
            res = await page.request.get(origin + await link.get_attribute("href"))
            assert res.ok and (await res.body()).startswith(b"%PDF")
            archive = page.get_by_role("link", name="보관본 PDF 다운로드")
            res = await page.request.get(origin + await archive.get_attribute("href"))
            assert res.ok and (await res.body()).startswith(b"%PDF")

            await button("재결재 요청").click()
            await page.get_by_label("처리 범위").select_option("stage")
            await page.get_by_label("처리 대상").select_option("3")
            await button("대상 확인").click()
            await button("재결재 요청 확정").click()
            await expect(page.get_by_text("재결재 · 교장 선생님 최종 결재 대기")).to_be_visible()
            await expect(link).to_have_count(0)
            await expect(page.get_by_text("재결재 전 이력", exact=False).first).to_be_visible()
            await button("목록으로").click()
            await button("운영 설정").click()
            await expect(
                page.get_by_role("heading", name="알림 전송 현황")
            ).to_be_visible()
            await logout()
            await student("기안서 제출")
            await button("기존 파일로 접수").click()
            receipts = []

            async def lose_first_two_responses(route):
                if route.request.method != "POST":
                    await route.continue_()
                    return
                response = await route.fetch()
                assert response.status == 201
                receipts.append(await response.json())
                if len(receipts) <= 2:
                    await route.fulfill(status=503, json={"error": "테스트 응답 지연"})
                else:
                    await route.fulfill(response=response)

            await page.route("**/api/docs", lose_first_two_responses)
            upload = page.locator('input[type="file"]')
            await upload.set_input_files(
                {
                    "name": "A.pdf",
                    "mimeType": "application/pdf",
                    "buffer": f.school_pdf([("수학", "First activity")]),
                }
            )
            for _ in range(2):
                await button("접수하기").click()
                await expect(page.get_by_role("alert")).to_have_text("테스트 응답 지연")
                await expect(button("접수하기")).to_be_enabled()
            await upload.set_input_files(
                {
                    "name": "B.pdf",
                    "mimeType": "application/pdf",
                    "buffer": f.school_pdf([("수학", "Second activity")]),
                }
            )
            await button("접수하기").click()
            await expect(page.locator("#toast")).to_contain_text("접수번호")
            assert (
                len(receipts) == 3
                and receipts[0] == receipts[1]
                and receipts[1] != receipts[2]
            )
            await logout()
            await staff("teacher")
            await page.locator(".docrow").filter(has_text=receipts[2]["code"]).click()
            await expect(button("결재 완료")).to_be_visible()
            await logout()
            await page.unroute("**/api/docs")
            await student("기안서 제출")
            await check_scanner(page, button, f)
            await button("목록으로").click()
            await button("기안서 접수").click()
            await button("기존 파일로 접수").click()
            await page.locator('input[type="file"]').set_input_files({
                "name": "Scan review.pdf", "mimeType": "application/pdf",
                "buffer": f.school_pdf([("수학", "Class assignment")]),
            })
            await page.get_by_label("과목 표시나 서명을 관리자가 확인한 후 접수").check()
            await button("접수하기").click()
            await expect(page.get_by_role("heading", name="관리자 인식 확인 대기")).to_be_visible()
            await button("확인").click()
            await logout()
            await staff("office", admin=True)
            await button("운영 설정").click()
            await button("인식 확인·보정").click()
            await page.get_by_label("1쪽 · 1번째 줄").select_option("과학")
            await button("확인 후 결재 시작").click()
            await expect(button("인식 확인·보정")).to_have_count(0)
            await button("이 브라우저를 로비 스캐너로 등록").click()
            await button("로비 스캐너 등록").click()
            await expect(button("로비 스캐너 등록 해제")).to_be_visible()
            await logout()
            await button("기안서 제출").click()
            await expect(button("스캔 시작")).to_be_visible()
            template = page.get_by_role("link", name="작성용 기안서 양식 열기 (PDF)")
            res = await page.request.get(origin + await template.get_attribute("href"))
            assert res.ok and (await res.body()).startswith(b"%PDF")
            await expect(button("기존 파일로 접수")).to_have_count(0)
            await page.clock.fast_forward(31000)
            await expect(button("스캔 시작")).to_have_count(0)
            await button("기안서 제출").click()
            await check_scanner(page, button, f, kiosk=True)
            await expect(button("교직원 로그인")).to_be_visible()
            assert not errors, errors
            await browser.close()
        print(
            "Browser acceptance passed: 390px and 1280px, private draft, subject refusal, idle clear, final PDF, "
            "retried uploads, lobby scanner, scoped reapproval, review correction and paired kiosk."
        )
    finally:
        await runner.cleanup()
        f.close()


if __name__ == "__main__":
    asyncio.run(run())
