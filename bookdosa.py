from flask import Flask, request, jsonify
import os
import requests
import openai
import threading

app = Flask(__name__)

# OpenAI API 키 설정
openai.api_key = os.getenv("OPENAI_API_KEY")
last_generated_image = None  # 서버 시작 시 초기화

def is_book_related_question(user_query):
    """
    책 관련 키워드를 포함하는지 먼저 확인한 후, OpenAI API로 최종 검증.
    """
    book_keywords = ["책", "추천", "표지", "이미지", "도서", "장르"]
    if not any(keyword in user_query for keyword in book_keywords):
        return False  # 키워드가 없는 경우 False 반환

    # OpenAI API 호출로 최종 검증
    try:
        response = openai.ChatCompletion.create(
            model="gpt-3.5-turbo",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "당신은 사용자의 질문이 책과 관련된지 여부를 판단하는 역할을 합니다. "
                        "질문이 다음과 관련된 경우 'True'라고 답하세요: "
                        "책 추천 (장르, 작가, 테마에 따른 추천). "
                        "예를 들어,'판타지 책 추천해줘'는 'True'입니다. "
                        "반면, '오늘 날씨 어때?', '음식점 추천해줘'는 'False'입니다. "
                        "오직 'True' 또는 'False'만 출력하세요."
                    )
                },
                {"role": "user", "content": user_query}
            ],
            max_tokens=5,
            temperature=0
        )
        answer = response['choices'][0]['message']['content'].strip().lower()
        print(f"OpenAI 판단 결과: {answer}")  # 디버깅 로그 추가
        return answer == "true"
    except Exception as e:
        print(f"Error validating question: {e}")
        return False

def refine_prompt_with_chatgpt(user_prompt):
    try:
        response = openai.ChatCompletion.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": "사용자의 요청을 OpenAI DALL-E 모델에 적합한 이미지 프롬프트로 변환하세요. 그리고 영어로 번역하세요"},
                {"role": "user", "content": f"사용자가 요청한 내용: {user_prompt}"}
            ],
            max_tokens=100,
            temperature=0.7
        )
        refined_prompt = response['choices'][0]['message']['content']
        print(f"Refined prompt: {refined_prompt}")
        return refined_prompt
    except Exception as e:
        print(f"Error refining prompt: {e}")
        return user_prompt  # 실패 시 원본 프롬프트 반환

def generate_image(prompt):
    global last_generated_image
    try:
        response = openai.Image.create(
            prompt=prompt,
            n=1,
            size="256x256"
        )
        last_generated_image = response['data'][0]['url']
        print(f"Image generated successfully: {last_generated_image}")
    except Exception as e:
        print(f"Error generating image: {e}")
        last_generated_image = None

@app.route('/dialogflow_webhook', methods=['POST'])
def dialogflow_webhook():
    try:
        req = request.get_json()
        print("Request received from Dialogflow:", req)  # 요청 데이터 출력

        # Intent 이름 및 사용자 입력 추출
        intent_name = req['queryResult']['intent']['displayName']
        user_query = req['queryResult']['queryText']
        parameters = req['queryResult'].get('parameters', {})  # 안전한 접근

        # Intent 처리
        if intent_name == "SearchBooks":
            return handle_search_books(parameters)

        if intent_name == "RecommendBooks":
            # 책 관련 여부 검증
            if not is_book_related_question(user_query):
                return jsonify({
                "fulfillmentText": (
                    "질문이 책과 관련된 질문이 아닙니다. 😊\n"
                    "책과 관련된 질문을 입력해주세요. 예: '판타지 소설 추천해줘.'"
                )
            })

            response_text = call_chatgpt_api(user_query)
            return jsonify({
                "fulfillmentText": response_text + "\n\n추가 추천을 원하시면 책 제목, 작가 이름, 원하는 장르 또는 분위기를 입력해주세요."
            })

        if intent_name == "RecommendBooks - Another":
            response_text = call_chatgpt_api(user_query)  # 동일한 프롬프트로 추가 추천 요청
            return jsonify({
                "fulfillmentText": f"{response_text}\n\n더 필요한 게 있으면 말씀해주세요!"
            })

        # Intent 처리
        if intent_name == "GenerateImage":
            # 비동기로 이미지 생성 시작
            threading.Thread(target=generate_image, args=(refine_prompt_with_chatgpt(user_query),)).start()

            # 사용자에게 이미지 준비 중 메시지 반환
            return jsonify({
                "fulfillmentText": (
                    "이미지 생성 중입니다! 약간의 시간이 소요됩니다. "
                    "잠시 뒤에 '이미지 보여줘'라고 입력하시면 생성된 이미지를 보여드릴게요. 😊"
                )
            })
        
        if intent_name == "ShowImage":
            global last_generated_image
            if last_generated_image:
                image_url = last_generated_image  # 임시 변수에 저장
                last_generated_image = None  # 이미지 초기화
                return jsonify({
                    "fulfillmentText": f"요청하신 이미지를 확인하세요:\n{image_url}"
                })
                
            else:
                return jsonify({
                    "fulfillmentText": "아직 이미지가 준비되지 않았습니다. 잠시 뒤 다시 요청해주세요!"
                })    

        # 기본 처리
        return jsonify({"fulfillmentText": "요청을 처리할 수 없습니다."})

    except Exception as e:
        print(f"Error: {e}")
        return jsonify({"fulfillmentText": f"서버에서 오류가 발생했습니다: {str(e)}"}), 500

# SearchBooks Intent 처리 함수
def handle_search_books(parameters):
    book_name = parameters.get('book_name', '').strip()
    author_name = parameters.get('author_name', '').strip()

    if not book_name and not author_name:
        return jsonify({"fulfillmentText": "책 제목이나 작가 이름 중 하나를 입력해주세요."})

    # Google Books API 호출
    search_query = book_name if book_name else author_name
    books = search_google_books(search_query)

    if books and isinstance(books, list):
        response_text = f"'{search_query}'에 대한 검색 결과:\n"
        for book in books:
            response_text += (
                f"- 제목: {book['title']}\n"
                f"  저자: {', '.join(book['authors'])}\n"
                f"  설명: {book['description']}\n\n"
            )
        return jsonify({"fulfillmentText": response_text})
    else:
        return jsonify({"fulfillmentText": "책을 찾을 수 없습니다."})

# ChatGPT API 호출 함수
def call_chatgpt_api(prompt):
    try:
        response = openai.ChatCompletion.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": f"사용자 요청: {prompt}. 추천 도서를 제공해주세요."}],
            max_tokens=300,
            temperature=0.7
        )
        return response['choices'][0]['message']['content']
    except Exception as e:
        print(f"Error calling ChatGPT: {e}")
        return "ChatGPT API 호출 중 오류가 발생했습니다."

# Google Books API 호출 함수
def search_google_books(query):
    try:
        api_key = os.getenv("GOOGLE_BOOKS_API_KEY")
        if not api_key:
            raise EnvironmentError("Google Books API 키가 설정되지 않았습니다.")

        url = f"https://www.googleapis.com/books/v1/volumes?q={query}&key={api_key}"
        response = requests.get(url)
        response.raise_for_status()
        books_data = response.json()

        if 'items' in books_data:
            books = []
            for book in books_data["items"][:3]:
                volume_info = book.get("volumeInfo", {})
                books.append({
                    "title": volume_info.get("title", "제목 없음"),
                    "authors": volume_info.get("authors", ["저자 없음"]),
                    "description": volume_info.get("description", "설명이 없습니다.")[:100] + "...",
                    "publisher": volume_info.get("publisher", "출판사 없음"),
                    "publishedDate": volume_info.get("publishedDate", "출판일 없음")
                })
            return books
        else:
            return []
    except requests.exceptions.RequestException as e:
        print(f"HTTP 요청 실패: {e}")
        return [{"error": "Google Books API 호출에 실패했습니다."}]
    except Exception as e:
        print(f"Unexpected Error: {e}")
        return [{"error": str(e)}]
    
if __name__ == '__main__':
    app.run(port=8080, debug=True)
