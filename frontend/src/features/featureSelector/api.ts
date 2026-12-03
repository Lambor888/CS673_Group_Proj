import { request } from '../requestHandler'

export interface Dataset {
    country: string
    images: string[]

}


export function loadDataset(token: string, ind: number){
    return request<Dataset>(`/api/selector/${ind}`, 'lobbypage', {
        method:'GET'
        }, token)
}