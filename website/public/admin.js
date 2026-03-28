document.addEventListener('DOMContentLoaded', () => {
    const subjectSelect = document.getElementById('subject-select');
    const resultArea = document.getElementById('result-area');

    function getSubjectId() {
        const id = subjectSelect.value;
        if (!id) { alert('Please select a subject first.'); return null; }
        return id;
    }

    function showResult(data) {
        resultArea.textContent = JSON.stringify(data, null, 2);
    }

    async function apiCall(url, method = 'GET') {
        try {
            const res = await fetch(url, { method, credentials: 'include' });
            const data = await res.json();
            showResult(data);
        } catch (err) {
            showResult({ error: err.message });
        }
    }

    // Load subjects
    async function loadSubjects() {
        const res = await fetch('/api/subjects', { credentials: 'include' });
        if (res.ok) {
            const { data } = await res.json();
            subjectSelect.innerHTML = '<option value="">-- Select subject --</option>';
            data.forEach(s => {
                const opt = document.createElement('option');
                opt.value = s.id;
                opt.textContent = s.name;
                subjectSelect.appendChild(opt);
            });
        }
    }

    document.getElementById('btn-maintenance').addEventListener('click', () => {
        const id = getSubjectId(); if (!id) return;
        resultArea.textContent = 'Running maintenance...';
        apiCall(`/api/subjects/${id}/maintenance`, 'POST');
    });

    document.getElementById('btn-evict').addEventListener('click', () => {
        const id = getSubjectId(); if (!id) return;
        apiCall(`/api/subjects/${id}/cache/evict`, 'POST');
    });

    document.getElementById('btn-invalidate').addEventListener('click', () => {
        const id = getSubjectId(); if (!id) return;
        apiCall(`/api/subjects/${id}/cache`, 'DELETE');
    });

    document.getElementById('btn-feedback').addEventListener('click', () => {
        const id = getSubjectId(); if (!id) return;
        apiCall(`/api/subjects/${id}/feedback`);
    });

    loadSubjects();
});
